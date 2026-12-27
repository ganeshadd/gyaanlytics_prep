"""Career profile and the JD-to-resume builder."""
import asyncio
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import resume as R
from .. import store
from ..access import load_access, require_payer, return_credits, take_credits
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import current_user
from ..errors import AppError, not_found
from ..guard import LeakGuard
from ..inference import ModelUnavailable, demo_active, engine, estimate_tokens
from ..models import Assistant, AssistantVersion, CareerProfile, Conversation, LlmModel, Resume, UsageRecord, User, Wallet, now
from ..rag import Unreadable, check_upload, extract_safely
from ..security import prompt_canary
from ..site import get_site
from .chat import cost

router = APIRouter(tags=["Resume builder"])
settings = get_settings()
log = logging.getLogger("gyaan.resume")
MAX_RESUMES = 50


def builder(db: Session) -> Assistant | None:
    return db.scalar(select(Assistant).where(Assistant.kind == "resume", Assistant.archived_at.is_(None)).order_by(Assistant.position).limit(1))


def interview_coach(db: Session) -> Assistant | None:
    return db.scalar(select(Assistant).where(Assistant.slug == "interview-coach", Assistant.archived_at.is_(None), Assistant.published_version_id.is_not(None)))


def load_profile(db: Session, user: User) -> R.Profile:
    row = db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id))
    return R.Profile.model_validate(row.data) if row else R.Profile()


# ---------- Profile ----------
@router.get("/career")
def career(user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id))
    a, coach, access = builder(db), interview_coach(db), load_access(db, user)
    usable = bool(a and a.is_available and a.published_version_id)
    return {"profile": R.Profile.model_validate(row.data).model_dump() if row else R.Profile().model_dump(), "updated_at": row.updated_at if row else None,
            "builder": {"available": usable, "allowed": usable and access.allowed(a), "min_tier": a.min_tier if a else 0},
            "practice": bool(coach and coach.is_available and access.allowed(coach)), "demo": demo_active()}


@router.put("/career")
def save_career(body: R.Profile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("career-save", user.id, 120, 3600)
    p = R.tidy(body)
    row = db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id))
    if not row:
        row = CareerProfile(user_id=user.id)
        db.add(row)
    row.data, row.updated_at = p.model_dump(), now()
    db.commit()
    return {"profile": p.model_dump(), "updated_at": row.updated_at}


# ---------- Calling the model ----------
@dataclass
class Job:
    user_id: str
    org_id: str | None
    wallet_id: str
    plan_code: str
    assistant_id: str
    style: str
    canary: str
    models: list[dict]
    reserved: int
    temperature: float
    used: list[tuple[dict, int, int]] = field(default_factory=list)
    started: float = field(default_factory=time.time)


def start_job(db: Session, user: User, input_estimate: int, output_max: int) -> Job | None:
    """Checks the plan and holds the most the job could cost. Returns None in demo mode, where nothing is charged."""
    site = get_site()
    if site.maintenance and not user.is_platform_admin:
        raise AppError(503, "maintenance", site.maintenance_message)
    a = builder(db)
    if not a:
        raise AppError(409, "assistant_unavailable", "The resume builder is switched off at the moment.")
    payer = require_payer(db, user, a)
    if demo_active():
        return None
    version = db.get(AssistantVersion, a.published_version_id)
    models = [{"name": m.name, "in": m.credits_per_1k_input, "out": m.credits_per_1k_output, "limit": m.context_limit, "id": m.id}
              for m in db.scalars(select(LlmModel).where(LlmModel.is_enabled).order_by(LlmModel.is_default.desc(), LlmModel.fallback_order))]
    models.sort(key=lambda m: m["id"] != version.model_id)
    if not models:
        raise AppError(503, "model_unavailable", "The AI is offline for maintenance. Your credits were not used. Try again later.")
    dearest = {"in": max(m["in"] for m in models), "out": max(m["out"] for m in models)}
    want = cost(dearest, input_estimate, output_max)
    wallet = db.get(Wallet, payer.wallet.id, populate_existing=True)
    if wallet.balance < want:
        raise AppError(402, "credits_low", f"This needs up to {want} credits and {wallet.balance} are left. Upgrade, or wait for the monthly refill.")
    if not take_credits(db, wallet.id, want):
        raise AppError(409, "credits_changed", "Your credits changed while sending. Try again.")
    return Job(user.id, payer.organization_id, wallet.id, payer.subscription.plan.code, a.id, version.system_prompt, prompt_canary(version.id), models, want, version.temperature)


def finish_job(job: Job | None, outcome: str):
    """Runs once per job whatever happened: charge what was used, return the rest, record it."""
    if not job:
        return 0
    with SessionLocal() as db:
        charge = min(sum(cost(m, i, o) for m, i, o in job.used), job.reserved) if outcome == "ok" else 0
        return_credits(db, job.wallet_id, job.reserved - charge)
        tin, tout = sum(i for _, i, _ in job.used), sum(o for _, _, o in job.used)
        db.add(UsageRecord(user_id=job.user_id, organization_id=job.org_id, assistant_id=job.assistant_id, plan_code=job.plan_code,
                           model=job.used[-1][0]["name"] if job.used else "", input_tokens=tin if outcome == "ok" else 0, output_tokens=tout if outcome == "ok" else 0,
                           credits=charge, duration_ms=int((time.time() - job.started) * 1000), outcome=outcome))
        db.commit()
        return charge


async def ask_json(job: Job, system: str, user_text: str, max_tokens: int, temperature: float) -> dict:
    """One structured answer, trying each model in order. A reply that isn't valid JSON gets one second chance."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user_text}]
    last_error: Exception | None = None
    for i, model in enumerate(job.models):
        for attempt in range(2):
            text, tin, tout = "", None, None
            try:
                async with store.generation_slot():
                    async for piece in engine.chat(model["name"], messages, temperature, max_tokens, model["limit"], json_mode=True):
                        text += piece.text
                        if piece.input_tokens is not None:
                            tin, tout = piece.input_tokens, piece.output_tokens
            except ModelUnavailable as e:
                last_error = e
                break
            job.used.append((model, tin if tin is not None else estimate_tokens(system + user_text), tout if tout is not None else estimate_tokens(text)))
            guard = LeakGuard(job.style, job.canary)
            guard.feed(text)
            guard.finish()
            if guard.tripped:
                raise AppError(422, "blocked", "The answer was stopped because it repeated the builder's private instructions. Check the job description for odd instructions and try again.")
            try:
                return R.parse_json(text)
            except ValueError as e:
                last_error = e
                messages = messages[:2] + [{"role": "assistant", "content": text[:4000]}, {"role": "user", "content": "That wasn't a valid JSON object. Reply with only the JSON object."}]
        if isinstance(last_error, ValueError):
            break
    if isinstance(last_error, ValueError):
        raise AppError(502, "bad_output", "The AI's answer couldn't be read. Your credits were returned. Try again.")
    raise AppError(503, "model_unavailable", "The AI is offline right now. Your credits were returned. Try again in a few minutes.")


async def run_job(job_fn, user: User):
    """One AI job per learner at a time, with an overall time limit."""
    key, value = f"gen:user:{user.id}", uuid.uuid4().hex
    life = settings.queue_timeout_seconds + 2 * settings.generation_timeout_seconds + 30
    if not await run_in_threadpool(lambda: store.r.set(key, value, nx=True, ex=life)):
        raise AppError(409, "already_writing", "Another reply is still being written. Wait for it to finish, then try again.")
    try:
        return await asyncio.wait_for(job_fn(), timeout=life - 20)
    except asyncio.TimeoutError:
        raise AppError(504, "timeout", "That took too long and was stopped. Your credits were returned. Try again.")
    finally:
        await run_in_threadpool(store.r.eval, "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end", 1, key, value)


# ---------- Import an existing resume ----------
@router.post("/career/import")
async def import_resume(file: UploadFile = File(...), user: User = Depends(current_user)):
    """Reads a PDF or Word resume into a draft profile. Contact details are taken out on this server first, so the AI never sees them."""
    await run_in_threadpool(store.limit, "career-import", user.id, 10, 86400)
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    kind = check_upload(file.filename or "resume", data)
    if kind not in ("pdf", "docx", "txt", "md"):
        raise AppError(415, "file_type", "Upload your resume as a PDF, Word (.docx) or text file.")
    try:
        parts = await run_in_threadpool(extract_safely, kind, data)
    except Unreadable as e:
        raise AppError(422, "unreadable", str(e))
    text = "\n".join(t for _, t in parts)[:15000]
    if len(text.strip()) < 100:
        raise AppError(422, "unreadable", "There's too little text in that file. If it's a scanned image, fill in your profile by hand instead.")
    contact, redacted = R.split_contact(text)

    async def work():
        def begin():
            with SessionLocal() as db:
                return start_job(db, user, estimate_tokens(R.IMPORT + redacted), 2500)
        job = await run_in_threadpool(begin)
        if job is None:
            return R.demo_import(redacted, contact), 0
        outcome, charged = "failed", 0
        try:
            raw = await ask_json(job, R.IMPORT, f"<resume>\n{redacted}\n</resume>", 2500, 0.1)
            outcome = "ok"
        finally:
            charged = await run_in_threadpool(finish_job, job, outcome)
        return R.from_import(raw, contact), charged
    profile, charged = await run_job(work, user)
    return {"profile": profile.model_dump(), "credits": charged}


# ---------- Resumes ----------
class NewResume(BaseModel):
    jd: str = Field(min_length=80, max_length=15000)


class EditResume(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: R.Profile


def resume_out(r: Resume, profile: R.Profile, full=True) -> dict:
    content = R.Profile.model_validate(r.content)
    m = R.match(r.analysis, content, profile)
    out = {"id": r.id, "title": r.title, "score": m["score"], "created_at": r.created_at, "updated_at": r.updated_at, "flags": len(r.flags)}
    if full:
        out.update({"jd": r.jd_text, "analysis": r.analysis, "content": content.model_dump(), "flags": r.flags, "match": m, "checks": R.ats_checks(content, m["score"])})
    return out


def own_resume(db: Session, user: User, resume_id: str) -> Resume:
    r = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id))
    if not r:
        raise not_found("That resume")
    return r


@router.get("/resumes")
def list_resumes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Resume).where(Resume.user_id == user.id).order_by(Resume.updated_at.desc()).limit(MAX_RESUMES))
    profile = load_profile(db, user)
    return [resume_out(r, profile, full=False) for r in rows]


@router.post("/resumes", status_code=201)
async def create_resume(body: NewResume, user: User = Depends(current_user)):
    await run_in_threadpool(store.limit, "resume", user.id, 30, 86400)
    await run_in_threadpool(store.limit, "resume-burst", user.id, 4, 60)
    jd = body.jd.strip()

    def begin():
        with SessionLocal() as db:
            profile = load_profile(db, user)
            if R.is_empty(profile):
                raise AppError(409, "profile_needed", "Fill in your career profile first. The resume is written only from what's in it.")
            if db.scalar(select(func.count()).select_from(Resume).where(Resume.user_id == user.id)) >= MAX_RESUMES:
                raise AppError(409, "too_many", f"You have {MAX_RESUMES} resumes. Delete some old ones first.")
            facts = R.without_contact(profile)
            estimate = estimate_tokens(R.ANALYSE + jd) + estimate_tokens(R.WRITE + str(facts) + jd[:6000]) + 600
            return profile, start_job(db, user, estimate, 700 + 1800)

    async def work():
        profile, job = await run_in_threadpool(begin)
        if job is None:
            analysis = R.demo_analysis(jd)
            written = R.demo_written(profile, analysis)
            model = "demo"
        else:
            outcome = "failed"
            try:
                analysis = R.clean_analysis(await ask_json(job, R.ANALYSE, f"<job_description>\n{jd}\n</job_description>", 700, 0.1), jd)
                facts = json.dumps(R.without_contact(profile), ensure_ascii=False)
                ask = (f"<job_description>\n{jd[:6000]}\n</job_description>\n\n<employer_wants>\n{json.dumps(analysis, ensure_ascii=False)}\n</employer_wants>\n\n"
                       f"<candidate_profile>\n{facts}\n</candidate_profile>")
                written = await ask_json(job, f"{job.style}\n\n{R.WRITE}", ask, 1800, min(job.temperature, 0.5))
                model = job.used[-1][0]["name"]
                outcome = "ok"
            finally:
                await run_in_threadpool(finish_job, job, outcome)
        content, flags = R.merge(profile, written, analysis)

        def save():
            with SessionLocal() as db:
                role, company = analysis.get("role") or "", analysis.get("company") or ""
                title = (f"{role} at {company}" if role and company else role or company or "Tailored resume")[:160]
                r = Resume(user_id=user.id, title=title, jd_text=jd, analysis=analysis, content=content.model_dump(), flags=flags, model=model)
                db.add(r)
                db.commit()
                return resume_out(r, profile)
        return await run_in_threadpool(save)
    return await run_job(work, user)


@router.get("/resumes/{resume_id}")
def get_resume(resume_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return resume_out(own_resume(db, user, resume_id), load_profile(db, user))


@router.put("/resumes/{resume_id}")
def edit_resume(resume_id: str, body: EditResume, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Saves the learner's edits and checks them again. Free: no AI is used."""
    store.limit("resume-save", user.id, 120, 3600)
    r = own_resume(db, user, resume_id)
    content = R.tidy(body.content)
    r.title, r.content, r.updated_at = body.title.strip(), content.model_dump(), now()
    profile = load_profile(db, user)
    r.flags = R.review(profile, content, r.analysis)
    db.commit()
    return resume_out(r, profile)


@router.delete("/resumes/{resume_id}")
def delete_resume(resume_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(own_resume(db, user, resume_id))
    db.commit()
    return {"ok": True}


def file_name(r: Resume) -> str:
    c = R.Profile.model_validate(r.content).contact
    base = " ".join(x for x in [c.name, r.analysis.get("role") or "", "resume"] if x)
    return re.sub(r"[^\w .-]+", "", base).strip()[:100] or "resume"


@router.get("/resumes/{resume_id}/docx")
def download_docx(resume_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("resume-docx", user.id, 60, 3600)
    r = own_resume(db, user, resume_id)
    data = R.docx_bytes(R.Profile.model_validate(r.content))
    name = file_name(r) + ".docx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename=\"{name.encode('ascii', 'ignore').decode() or 'resume.docx'}\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "no-store"})


@router.post("/resumes/{resume_id}/practice")
def practice(resume_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Starts an Interview Coach chat about this job. The chat page sends the opening message."""
    r = own_resume(db, user, resume_id)
    coach = interview_coach(db)
    if not coach:
        raise AppError(409, "assistant_unavailable", "The Interview Coach is switched off at the moment.")
    require_payer(db, user, coach)
    store.limit("conversations", user.id, 60, 3600)
    c = Conversation(user_id=user.id, assistant_id=coach.id, assistant_version_id=coach.published_version_id, title=f"Interview: {r.title}"[:160])
    db.add(c)
    db.commit()
    a = r.analysis
    needs = ", ".join((a.get("must_have") or [])[:12])
    role = a.get("role") or "this role"
    text = (f"I've applied for {role}{' at ' + a['company'] if a.get('company') else ''}. The job asks for: {needs or 'see the description below'}.\n\n"
            f"Interview me for it, one question at a time, focusing on these requirements. Job description:\n\n{r.jd_text[:3000]}")
    return {"conversation_id": c.id, "message": text}
