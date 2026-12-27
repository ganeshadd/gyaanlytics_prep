import random

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import store
from ..content.learning import BY_SLUG, SUBJECTS
from ..content.questions import BANK, BY_ID
from ..db import get_db
from ..deps import current_user
from ..errors import AppError, not_found
from ..grading import grade
from ..models import AssessmentAttempt, Assistant, TopicProgress, User, now

router = APIRouter()
QUESTIONS_PER_ATTEMPT = 5


def progress(db, user) -> dict[tuple[str, str], str]:
    return {(p.subject, p.topic): p.status for p in db.scalars(select(TopicProgress).where(TopicProgress.user_id == user.id))}


def recent_results(db, user) -> dict[tuple[str, str], float]:
    """Latest mark for each topic, newest attempt first."""
    seen: dict[tuple[str, str], float] = {}
    for a in db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.submitted_at.is_not(None)).order_by(AssessmentAttempt.submitted_at.desc()).limit(40)):
        by_topic: dict[str, list[float]] = {}
        for r in a.results:
            by_topic.setdefault(r["topic"], []).append(r["points"])
        for topic, points in by_topic.items():
            seen.setdefault((a.subject, topic), sum(points) / len(points))
    return seen


def recommend(db, user) -> dict | None:
    """One next step, and always the reason for it."""
    done, marks = progress(db, user), recent_results(db, user)
    weak = sorted((m, k) for k, m in marks.items() if m < 0.6 and k[0] in BY_SLUG)
    if weak:
        subject, topic = weak[0][1]
        t = next((t for t in BY_SLUG[subject]["topics"] if t["slug"] == topic), None)
        if t:
            return {"subject": subject, "topic": topic, "title": t["title"], "subject_name": BY_SLUG[subject]["name"], "reason": f"You scored {round(weak[0][0] * 100)}% on this in your last check."}
    active = [p.subject for p in db.scalars(select(TopicProgress).where(TopicProgress.user_id == user.id).order_by(TopicProgress.updated_at.desc())) if p.subject in BY_SLUG]
    for slug in dict.fromkeys(active):
        for t in BY_SLUG[slug]["topics"]:
            if done.get((slug, t["slug"])) != "done":
                return {"subject": slug, "topic": t["slug"], "title": t["title"], "subject_name": BY_SLUG[slug]["name"], "reason": f"It's the next unfinished topic in {BY_SLUG[slug]['name']}."}
    return None


@router.get("/learning/paths", tags=["Learning"])
def paths(user: User = Depends(current_user), db: Session = Depends(get_db)):
    done = progress(db, user)
    return {"next": recommend(db, user), "subjects": [
        {"slug": s["slug"], "name": s["name"], "about": s["about"], "total": len(s["topics"]),
         "done": sum(done.get((s["slug"], t["slug"])) == "done" for t in s["topics"]), "started": any(k[0] == s["slug"] for k in done)} for s in SUBJECTS]}


@router.get("/learning/paths/{subject}", tags=["Learning"])
def path(subject: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = BY_SLUG.get(subject)
    if not s:
        raise not_found("That subject")
    done, marks = progress(db, user), recent_results(db, user)
    mentor = db.scalar(select(Assistant).where(Assistant.slug == s["assistant"]))
    return {"slug": s["slug"], "name": s["name"], "about": s["about"], "assistant": {"slug": mentor.slug, "name": mentor.name} if mentor else None,
            "topics": [{**t, "status": done.get((subject, t["slug"]), "new"), "last_mark": marks.get((subject, t["slug"]))} for t in s["topics"]]}


class ProgressIn(BaseModel):
    status: str = Field(pattern="^(started|done)$")


@router.post("/learning/paths/{subject}/{topic}", tags=["Learning"])
def set_progress(subject: str, topic: str, body: ProgressIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if subject not in BY_SLUG or topic not in {t["slug"] for t in BY_SLUG[subject]["topics"]}:
        raise not_found("That topic")
    from sqlalchemy.dialects.postgresql import insert
    db.execute(insert(TopicProgress).values(user_id=user.id, subject=subject, topic=topic, status=body.status, updated_at=now())
               .on_conflict_do_update(index_elements=["user_id", "subject", "topic"], set_={"status": body.status, "updated_at": now()}))
    db.commit()
    return {"ok": True}


# ---------- Assessments ----------
class Start(BaseModel):
    subject: str = Field(max_length=40)


class Submit(BaseModel):
    answers: dict[str, str | int | None] = Field(max_length=50)


def public_question(q: dict) -> dict:
    """Never includes the answer, the model answer or the explanation."""
    return {k: q[k] for k in ("id", "type", "text", "options") if k in q}


def own_attempt(db, user, attempt_id) -> AssessmentAttempt:
    a = db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.id == attempt_id, AssessmentAttempt.user_id == user.id).with_for_update())
    if not a:
        raise not_found("That check")
    return a


def attempt_out(a: AssessmentAttempt) -> dict:
    s = BY_SLUG.get(a.subject)
    base = {"id": a.id, "subject": a.subject, "subject_name": s["name"] if s else a.subject, "score": a.score, "submitted_at": a.submitted_at, "created_at": a.created_at,
            "questions": [public_question(BY_ID[i]) for i in a.question_ids if i in BY_ID]}
    if a.submitted_at and s:
        titles = {t["slug"]: t["title"] for t in s["topics"]}
        by_topic: dict[str, list[float]] = {}
        for r in a.results:
            by_topic.setdefault(r["topic"], []).append(r["points"])
        base |= {"answers": a.answers, "results": a.results,
                 "gaps": [{"topic": t, "title": titles.get(t, t), "mark": round(100 * sum(p) / len(p))} for t, p in by_topic.items() if sum(p) / len(p) < 0.6]}
    return base


@router.get("/assessments", tags=["Assessments"])
def attempts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.submitted_at.is_not(None)).order_by(AssessmentAttempt.submitted_at.desc()).limit(50))
    return {"subjects": [{"slug": s["slug"], "name": s["name"], "questions": min(QUESTIONS_PER_ATTEMPT, len(BANK[s["slug"]]))} for s in SUBJECTS],
            "history": [{"id": a.id, "subject": a.subject, "subject_name": BY_SLUG[a.subject]["name"] if a.subject in BY_SLUG else a.subject, "score": a.score, "submitted_at": a.submitted_at} for a in rows]}


@router.post("/assessments", status_code=201, tags=["Assessments"])
def start(body: Start, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.subject not in BANK:
        raise not_found("That subject")
    store.limit("assess", user.id, 40, 3600)
    bank = BANK[body.subject]
    last = db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.subject == body.subject).order_by(AssessmentAttempt.created_at.desc()).limit(1))
    seen = set(last.question_ids) if last else set()
    pool = random.sample(bank, len(bank))
    pool.sort(key=lambda q: q["id"] in seen)  # questions not in the last attempt come first
    chosen = pool[:QUESTIONS_PER_ATTEMPT]
    a = AssessmentAttempt(user_id=user.id, subject=body.subject, question_ids=[q["id"] for q in chosen])
    db.add(a)
    db.commit()
    return attempt_out(a)


@router.get("/assessments/{attempt_id}", tags=["Assessments"])
def get_attempt(attempt_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return attempt_out(own_attempt(db, user, attempt_id))


@router.post("/assessments/{attempt_id}/submit", tags=["Assessments"])
def submit(attempt_id: str, body: Submit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = own_attempt(db, user, attempt_id)
    if a.submitted_at:
        raise AppError(409, "already_submitted", "You've already submitted this check.")
    results, answers = [], {}
    for qid in a.question_ids:
        q = BY_ID[qid]
        answer = body.answers.get(qid)
        answers[qid] = answer[:4000] if isinstance(answer, str) else answer
        results.append({"id": qid, "topic": q["topic"], "why": q["why"], **grade(q, answers[qid])})
    a.answers, a.results = answers, results
    a.score = round(100 * sum(r["points"] for r in results) / len(results))
    a.submitted_at = now()
    db.commit()
    return attempt_out(a)
