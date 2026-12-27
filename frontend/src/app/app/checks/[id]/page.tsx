"use client";
import { Check, Minus, X } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Markdown } from "@/components/markdown";
import { Button, LinkButton, Load, Notice, useAction } from "@/components/ui";
import { api, refresh, useApi } from "@/lib/api";

type Q = { id: string; type: "choice" | "truefalse" | "short" | "code" | "sql"; text: string; options?: string[] };
type R = { id: string; points: number; expected: string; note: string; why: string };
type Attempt = { id: string; subject: string; subject_name: string; score: number | null; submitted_at: string | null; questions: Q[]; answers?: Record<string, string | null>; results?: R[]; gaps?: { topic: string; title: string; mark: number }[] };

function Answer({ q, value, set }: { q: Q; value: string; set: (v: string) => void }) {
  if (q.options) return <fieldset className="mt-4 max-w-2xl space-y-2"><legend className="sr-only">Choose one</legend>{q.options.map((o, n) => <label key={o} className={`flex min-h-12 items-center gap-3 rounded-md border px-4 py-2 ${value === String(n) ? "border-pen bg-pen-wash" : "border-edge hover:bg-desk"}`}><input type="radio" name={q.id} className="size-5 shrink-0 accent-pen" checked={value === String(n)} onChange={() => set(String(n))} />{o}</label>)}</fieldset>;
  const code = q.type === "sql" || q.type === "code";
  return <div className="mt-4 max-w-2xl"><label htmlFor={q.id} className="mb-1 block font-semibold">{q.type === "sql" ? "Your query" : q.type === "code" ? "Your answer" : "In a sentence or two"}</label><textarea id={q.id} rows={q.type === "code" ? 1 : q.type === "sql" ? 5 : 3} maxLength={4000} spellCheck={!code} autoCapitalize={code ? "off" : undefined} className={`field ${code ? "code" : ""}`} value={value} onChange={(e) => set(e.target.value)} /></div>;
}

export default function CheckPage() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), a = useApi<Attempt>(`/assessments/${id}`), { busy, run } = useAction();
  const [at, setAt] = useState(0), [answers, setAnswers] = useState<Record<string, string>>({});
  if (!a.data) return <div className="mx-auto max-w-3xl px-6 py-10"><Load of={a}>{null}</Load></div>;
  const d = a.data, q = d.questions[at], left = d.questions.filter((x) => !answers[x.id]?.trim()).length;
  const again = () => run("again", async () => { const n = await api("/assessments", { body: { subject: d.subject } }); router.push(`/app/checks/${n.id}`); });

  if (!d.submitted_at) return (
    <div className="mx-auto max-w-3xl px-4 py-7 sm:px-8 sm:py-10">
      <h1 className="text-2xl">{d.subject_name} check</h1>
      <nav aria-label="Questions" className="mt-4 mb-8 flex gap-2">{d.questions.map((x, n) => <button key={x.id} type="button" aria-label={`Question ${n + 1}${answers[x.id]?.trim() ? ", answered" : ""}`} aria-current={n === at ? "step" : undefined} onClick={() => setAt(n)} className={`min-h-10 flex-1 rounded-sm border font-semibold tabular-nums ${n === at ? "border-pen bg-pen text-pen-ink" : answers[x.id]?.trim() ? "border-pen bg-pen-wash" : "border-edge"}`}>{n + 1}</button>)}</nav>
      <div key={q.id}><div className="text-lg"><Markdown text={q.text} /></div><Answer q={q} value={answers[q.id] ?? ""} set={(v) => setAnswers({ ...answers, [q.id]: v })} /></div>
      <div className="mt-8 flex flex-wrap items-center gap-3">{at > 0 && <Button kind="plain" onClick={() => setAt(at - 1)}>Back</Button>}{at < d.questions.length - 1 ? <Button onClick={() => setAt(at + 1)}>Next question</Button> : <Button busy={busy === "submit"} onClick={() => run("submit", async () => { a.mutate(await api(`/assessments/${id}/submit`, { body: { answers } }), false); refresh("/assessments", "/learning"); })}>See my score</Button>}{at === d.questions.length - 1 && left > 0 && <span className="text-soft">{left} not answered yet</span>}</div>
    </div>
  );
  return (
    <div className="mx-auto max-w-4xl px-4 py-7 sm:px-8 sm:py-10">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-5"><div><h1 className="text-2xl">{d.subject_name} check</h1><p className="mt-2 text-6xl font-bold tabular-nums">{d.score}%</p></div><div className="flex gap-3"><Button busy={busy === "again"} onClick={again}>Try new questions</Button><LinkButton kind="plain" href="/app/checks">All checks</LinkButton></div></div>
      {!!d.gaps?.length && <div className="mb-9"><Notice><b>Worth another look:</b> {d.gaps.map((g, n) => <span key={g.topic}>{n > 0 && ", "}<a className="underline underline-offset-4" href={`/app/learn/${d.subject}?topic=${g.topic}`}>{g.title}</a></span>)}. Five questions are a pointer, not a full measure of your skill.</Notice></div>}
      <ol className="relative space-y-10"><span aria-hidden className="absolute inset-y-0 left-12 w-px bg-margin" />{d.questions.map((x, n) => { const r = d.results!.find((y) => y.id === x.id)!, mine = d.answers?.[x.id], text = x.options ? (mine != null && mine !== "" ? x.options[Number(mine)] : "") : mine; const ok = r.points === 1, part = r.points > 0 && !ok; return (
        <li key={x.id} className="grid grid-cols-[3rem_minmax(0,1fr)]"><span className={ok ? "text-tick" : part ? "text-warn" : "text-wrong"}>{ok ? <Check className="size-9" strokeWidth={3} aria-label="Right" /> : part ? <Minus className="size-9" strokeWidth={3} aria-label="Partly right" /> : <X className="size-9" strokeWidth={3} aria-label="Not right" />}</span>
          <div className="pl-6"><Markdown text={`**${n + 1}.** ${x.text}`} /><dl className="mt-4 max-w-2xl space-y-3"><div><dt className="text-soft">Your answer</dt><dd className={`whitespace-pre-wrap ${x.type === "sql" || x.type === "code" ? "code" : ""}`}>{text || "Not answered"}</dd></div>{!ok && <div><dt className="text-soft">{x.type === "short" ? "A model answer" : x.type === "sql" ? "One right query" : "Right answer"}</dt><dd className={`whitespace-pre-wrap ${x.type === "sql" || x.type === "code" ? "code" : ""}`}>{r.expected}</dd></div>}{r.note && <div className="text-soft">{r.note}</div>}<div>{r.why}</div></dl></div></li>); })}</ol>
    </div>
  );
}
