"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { scoreTone, type Career } from "@/components/resume";
import { Button, Empty, Field, LinkButton, Load, Notice, Page, Tag, useAction } from "@/components/ui";
import { api, date, useApi } from "@/lib/api";

type Item = { id: string; title: string; score: number | null; flags: number; updated_at: string };

export default function Resumes() {
  const career = useApi<Career>("/career"), list = useApi<Item[]>("/resumes"), router = useRouter(), { busy, run } = useAction(), [jd, setJd] = useState("");
  const c = career.data, p = c?.profile, filled = p && (p.experience.length || p.projects.length || p.education.length || p.skills.length);
  const write = () => run("write", async () => { const r = await api<{ id: string }>("/resumes", { body: { jd } }); await list.mutate(); router.push(`/app/resume/${r.id}`); }, "Resume ready");
  return <Page title="Resume builder" lead="Paste a job description and get a resume matched to it, written only from your career profile. It never adds skills you don't have.">
    <Load of={career}>{c && <>
      {!c.builder.available && <div className="mb-6"><Notice tone="warn">The resume builder is switched off at the moment.</Notice></div>}
      {c.builder.available && !c.builder.allowed && <div className="mb-6"><Notice tone="warn" action={<LinkButton size="sm" href="/app/plans">See plans</LinkButton>}>The resume builder isn't part of your plan.</Notice></div>}
      {c.demo && <div className="mb-6"><Notice>Demo mode: no AI is connected, so the resume isn't rewritten. Your skills are put in the order the job asks for, and the match score and checks work as normal.</Notice></div>}

      <section className="mb-10">
        {filled ? <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg bg-desk p-4 sm:p-5">
          <div><p className="font-semibold">Your career profile</p><p className="text-soft">{[p.experience.length && `${p.experience.length} ${p.experience.length === 1 ? "job" : "jobs"}`, p.projects.length && `${p.projects.length} ${p.projects.length === 1 ? "project" : "projects"}`, `${p.skills.length} skills`].filter(Boolean).join(", ")}{c.updated_at && `. Updated ${date(c.updated_at)}`}</p></div>
          <LinkButton kind="plain" href="/app/resume/profile">Edit profile</LinkButton></div>
          : <Empty title="Start with your career profile" action={<LinkButton href="/app/resume/profile">Set up my profile</LinkButton>}>Enter your experience, projects, education and skills once, or upload your current resume to fill it in. Every tailored resume is written from it.</Empty>}
      </section>

      {filled && c.builder.allowed && <section className="mb-12">
        <h2 className="mb-3">New resume</h2>
        <form onSubmit={(e) => { e.preventDefault(); write(); }} className="grid gap-4">
          <Field label="Job description" hint="Paste the whole posting, including requirements. It's read as information only.">{(f) => <textarea {...f} required minLength={80} maxLength={15000} rows={9} className="field" value={jd} onChange={(e) => setJd(e.target.value)} />}</Field>
          <div className="flex flex-wrap items-center gap-4"><Button type="submit" busy={busy === "write"} disabled={jd.trim().length < 80}>Write my resume</Button>{busy === "write" && <span role="status" className="text-soft">Reading the job description and tailoring your resume. This takes about 20 seconds.</span>}</div>
        </form></section>}

      <section><h2 className="mb-3">Your resumes</h2>
        <Load of={list}>{list.data?.length ? <ul className="divide-y divide-rule border-y border-rule">{list.data.map((r) => <li key={r.id}><a href={`/app/resume/${r.id}`} onClick={(e) => { e.preventDefault(); router.push(`/app/resume/${r.id}`); }} className="flex flex-wrap items-center justify-between gap-3 py-3 hover:bg-desk">
          <span className="font-medium">{r.title}</span>
          <span className="flex flex-wrap items-center gap-2 text-soft">{r.score !== null && <Tag tone={scoreTone(r.score)}>{r.score}% match</Tag>}{r.flags > 0 && <Tag tone="warn">{r.flags} to check</Tag>}{date(r.updated_at)}</span></a></li>)}</ul>
          : <p className="text-soft">Resumes you make appear here, so you can return to them, edit and download again.</p>}</Load></section>
    </>}</Load>
  </Page>;
}
