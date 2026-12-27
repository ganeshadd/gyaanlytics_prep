"use client";
import { Check } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Markdown } from "@/components/markdown";
import { Button, Load, Notice, useAction } from "@/components/ui";
import { api, ApiError, refresh, useApi } from "@/lib/api";

type Topic = { slug: string; title: string; goal: string; lesson: string; task: string; hint: string; status: "new" | "started" | "done"; last_mark: number | null };
type Path = { slug: string; name: string; about: string; assistant: { slug: string; name: string } | null; topics: Topic[] };

function Lesson() {
  const { subject } = useParams<{ subject: string }>(), search = useSearchParams(), router = useRouter();
  const p = useApi<Path>(`/learning/paths/${subject}`), { busy, run } = useAction();
  const [hint, setHint] = useState(false), [needPlan, setNeedPlan] = useState(false);
  const topics = p.data?.topics ?? [], i = Math.max(0, topics.findIndex((t) => t.slug === search.get("topic")) >= 0 ? topics.findIndex((t) => t.slug === search.get("topic")) : topics.findIndex((t) => t.status !== "done")), t = topics[i];
  const save = (status: string) => api(`/learning/paths/${subject}/${t.slug}`, { body: { status } }).then(() => refresh("/learning"));
  useEffect(() => { setHint(false); setNeedPlan(false); if (t?.status === "new") save("started"); }, [t?.slug]); // eslint-disable-line
  const ask = (text: string) => run("ask", async () => {
    try {
      const c = await api("/conversations", { body: { assistant_id: p.data!.assistant!.slug } });
      sessionStorage.setItem(`draft:${c.id}`, text);
      router.push(`/app/chat/${c.id}`);
    } catch (e) { if (e instanceof ApiError && e.code === "plan_required") setNeedPlan(true); else throw e; }
  });
  const check = () => run("check", async () => { const a = await api("/assessments", { body: { subject } }); router.push(`/app/checks/${a.id}`); });
  return (
    <div className="mx-auto max-w-6xl px-4 py-7 sm:px-8 sm:py-10"><Load of={p}>{t && p.data && <div className="grid grid-cols-1 gap-x-12 gap-y-8 lg:grid-cols-[16rem_minmax(0,1fr)]">
      <div className="min-w-0"><Link href="/app/learn" className="text-pen hover:underline">All subjects</Link><h1 className="mt-1 mb-4 text-2xl">{p.data.name}</h1>
        <ol className="max-lg:flex max-lg:gap-2 max-lg:overflow-x-auto max-lg:pb-2">{topics.map((x, n) => <li key={x.slug} className="shrink-0"><Link href={`?topic=${x.slug}`} aria-current={n === i ? "step" : undefined} className={`flex min-h-11 items-center gap-3 rounded-md px-3 py-1.5 leading-tight ${n === i ? "bg-pen-wash font-semibold" : "hover:bg-desk"}`}><span className={`grid size-6 shrink-0 place-items-center rounded-full text-[0.9375rem] tabular-nums ${x.status === "done" ? "bg-tick text-page" : "border border-edge"}`}>{x.status === "done" ? <Check className="size-4" aria-label="Done" /> : n + 1}</span>{x.title}</Link></li>)}</ol></div>
      <article className="relative pl-6 sm:pl-12"><span aria-hidden className="absolute inset-y-0 left-1 w-px bg-margin sm:left-5" />
        <h2 className="text-3xl">{t.title}</h2><p className="mt-2 mb-6 text-lg text-soft">{t.goal}{t.last_mark !== null && ` You last scored ${Math.round(t.last_mark * 100)}% on this.`}</p>
        <Markdown text={t.lesson} />
        <section className="mt-9 max-w-[68ch] rounded-lg bg-desk p-5"><h3>Try it</h3><p className="mt-1">{t.task}</p>{hint ? <p className="mt-3 text-soft">Hint: {t.hint}</p> : <Button kind="quiet" size="sm" className="mt-2 -ml-3" onClick={() => setHint(true)}>Show a hint</Button>}</section>
        {p.data.assistant && <div className="mt-6 flex flex-wrap gap-3"><Button kind="plain" busy={busy === "ask"} onClick={() => ask(`I'm learning "${t.title}" in ${p.data!.name}. Explain it with a different example from the usual ones, then ask me one question to check I understood.`)}>Ask the {p.data.assistant.name}</Button><Button kind="plain" disabled={!!busy} onClick={() => ask(`Here is an exercise: ${t.task}\n\nDon't give me the answer. Ask me what I've tried first, then guide me.`)}>Get help with the task</Button></div>}
        {needPlan && <div className="mt-4"><Notice tone="warn" action={<Link href="/app/plans" className="font-semibold underline underline-offset-4">See plans</Link>}>Your plan doesn't include the {p.data.assistant?.name}. Every lesson and check is still yours to use.</Notice></div>}
        <div className="mt-9 flex flex-wrap gap-3 border-t border-rule pt-6">{t.status !== "done" ? <Button busy={busy === "done"} onClick={() => run("done", async () => { await save("done"); if (topics[i + 1]) router.push(`?topic=${topics[i + 1].slug}`); }, topics[i + 1] ? `Done. Next: ${topics[i + 1].title}` : "Done. That was the last topic")}>{topics[i + 1] ? "Mark as done and go on" : "Mark as done"}</Button> : topics[i + 1] && <Button onClick={() => router.push(`?topic=${topics[i + 1].slug}`)}>Next: {topics[i + 1].title}</Button>}
          <Button kind="quiet" busy={busy === "check"} onClick={check}>Check yourself on {p.data.name}</Button></div>
      </article></div>}</Load></div>
  );
}
export default function LessonPage() { return <Suspense><Lesson /></Suspense>; }
