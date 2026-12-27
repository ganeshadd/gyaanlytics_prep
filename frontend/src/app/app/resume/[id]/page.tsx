"use client";
import { Check, Download, MessageSquareText, Pencil, Printer, Trash2, X } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { clean, ProfileEditor, ResumeSheet, scoreTone, type Career, type ResumeFull } from "@/components/resume";
import { Button, FileButton, Load, Notice, Tag, Text, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="rounded-lg bg-desk p-4 sm:p-5"><h2 className="mb-3 text-lg">{title}</h2>{children}</section>;
}

export default function ResumePage() {
  const { id } = useParams<{ id: string }>(), r = useApi<ResumeFull>(`/resumes/${id}`), career = useApi<Career>("/career"), router = useRouter(), { busy, run } = useAction();
  const [draft, setDraft] = useState<ResumeFull | null>(null);
  const shown = draft ?? r.data;
  const save = () => run("save", async () => { const out = await api<ResumeFull>(`/resumes/${id}`, { method: "PUT", body: { title: draft!.title, content: clean(draft!.content) } }); await r.mutate(out, false); setDraft(null); }, "Resume saved and checked again");
  const practise = () => run("practise", async () => { const out = await api<{ conversation_id: string; message: string }>(`/resumes/${id}/practice`, { method: "POST" }); sessionStorage.setItem(`draft:${out.conversation_id}`, out.message); router.push(`/app/chat/${out.conversation_id}`); });
  const remove = () => { if (confirm("Delete this resume? Your career profile isn't affected.")) run("delete", async () => { await api(`/resumes/${id}`, { method: "DELETE" }); router.push("/app/resume"); }, "Resume deleted"); };
  return <div className="mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
    <Load of={r}>{shown && <>
      <header className="no-print mb-6 flex flex-wrap items-end justify-between gap-4">
        <div><p className="text-soft"><a className="underline underline-offset-4" href="/app/resume" onClick={(e) => { e.preventDefault(); router.push("/app/resume"); }}>Resume builder</a></p>
          {draft ? <Text label="Resume name" value={draft.title} maxLength={160} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /> : <h1>{shown.title}</h1>}</div>
        <div className="flex flex-wrap gap-2">{draft ? <><Button busy={busy === "save"} onClick={save}><Check />Save changes</Button><Button kind="plain" onClick={() => setDraft(null)}><X />Cancel</Button></> : <>
          <FileButton href={`/api/resumes/${id}/docx`} download><Download />Word</FileButton>
          <Button kind="plain" onClick={() => print()}><Printer />Save as PDF</Button>
          <Button kind="plain" onClick={() => setDraft(structuredClone(r.data!))}><Pencil />Edit</Button>
          {career.data?.practice && <Button kind="plain" busy={busy === "practise"} onClick={practise}><MessageSquareText />Practise the interview</Button>}
          <Button kind="quiet" size="icon" aria-label="Delete this resume" busy={busy === "delete"} onClick={remove}><Trash2 /></Button></>}</div>
      </header>

      <div className="resume-layout grid items-start gap-6 lg:grid-cols-[22rem_1fr]">
        <aside className="no-print grid gap-4 lg:sticky lg:top-6">
          {shown.flags.length > 0 && <section className="rounded-lg border-2 border-warn p-4 sm:p-5"><h2 className="mb-1 text-lg">Check before you send</h2><p className="mb-3 text-soft">The AI wrote these, but your profile doesn't back them up. Fix or remove anything that isn't true.</p>
            <ul className="grid gap-3">{shown.flags.map((f, i) => <li key={i}><p className="text-sm font-semibold">{f.where}</p><p className="text-sm italic">“{f.text.length > 140 ? f.text.slice(0, 140) + "…" : f.text}”</p><p className="text-sm text-warn">{f.problem}</p></li>)}</ul></section>}
          <Panel title="Match with the job">
            {shown.match.score !== null ? <p className="mb-3 flex items-baseline gap-2"><span className="text-4xl font-bold tabular-nums">{shown.match.score}%</span><Tag tone={scoreTone(shown.match.score)}>{shown.match.score >= 70 ? "Strong" : shown.match.score >= 45 ? "Fair" : "Weak"}</Tag></p> : <p className="mb-3 text-soft">No keywords were found in this job description.</p>}
            <p className="mb-3 text-sm text-soft">The share of the job's keywords your resume contains. Required ones count double.</p>
            {shown.match.matched.length > 0 && <><p className="text-sm font-semibold">Included</p><p className="mb-3 flex flex-wrap gap-1.5">{shown.match.matched.map((k) => <Tag key={k} tone="good">{k}</Tag>)}</p></>}
            {shown.match.unsupported.length > 0 && <><p className="text-sm font-semibold">On the resume, but not in your profile, so not counted</p><p className="mb-3 flex flex-wrap gap-1.5">{shown.match.unsupported.map((k) => <Tag key={k} tone="warn">{k}</Tag>)}</p></>}
            {shown.match.missing_must.length > 0 && <><p className="text-sm font-semibold">Required, not on your resume</p><p className="mb-3 flex flex-wrap gap-1.5">{shown.match.missing_must.map((k) => <Tag key={k} tone="bad">{k}</Tag>)}</p></>}
            {shown.match.missing_nice.length > 0 && <><p className="text-sm font-semibold">Nice to have, not on your resume</p><p className="mb-3 flex flex-wrap gap-1.5">{shown.match.missing_nice.map((k) => <Tag key={k}>{k}</Tag>)}</p></>}
            {(shown.match.missing_must.length > 0 || shown.match.missing_nice.length > 0 || shown.match.unsupported.length > 0) && <p className="text-sm text-soft">If you have these skills, add them to your <a className="underline underline-offset-4" href="/app/resume/profile">career profile</a> with an example, then make the resume again. If not, they're worth learning.</p>}
          </Panel>
          <Panel title="ATS checks"><ul className="grid gap-2">{shown.checks.map((c) => <li key={c.text} className="flex gap-2 text-sm">{c.ok ? <Check className="size-4 shrink-0 text-tick" aria-label="Passed" /> : <X className="size-4 shrink-0 text-wrong" aria-label="Needs work" />}<span>{c.text}</span></li>)}</ul></Panel>
          <details className="rounded-lg bg-desk p-4 sm:p-5"><summary className="font-semibold">Job description</summary><p className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap text-sm">{shown.jd}</p></details>
        </aside>

        <div className="min-w-0">
          {draft ? <div className="grid gap-6"><Notice>Edit the resume for this job only. Your career profile stays as it is. Saving checks everything again, at no cost.</Notice><ProfileEditor value={draft.content} onChange={(content) => setDraft({ ...draft, content })} /></div>
            : <ResumeSheet p={shown.content} />}
        </div>
      </div>
    </>}</Load>
  </div>;
}
