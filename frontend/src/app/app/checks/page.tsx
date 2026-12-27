"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button, Empty, Load, Page, useAction } from "@/components/ui";
import { api, dateTime, useApi } from "@/lib/api";

type Data = { subjects: { slug: string; name: string; questions: number }[]; history: { id: string; subject: string; subject_name: string; score: number; submitted_at: string }[] };
export default function Checks() {
  const d = useApi<Data>("/assessments"), router = useRouter(), { busy, run } = useAction();
  const last = (s: string) => d.data?.history.find((h) => h.subject === s);
  const interview = () => run("interview", async () => { const c = await api("/conversations", { body: { assistant_id: "interview-coach" } }); router.push(`/app/chat/${c.id}`); });
  return (
    <Page title="Check yourself" lead="Five questions, about five minutes. Nothing here uses credits, and you can retake any check with different questions.">
      <Load of={d}><ul className="grid border-t border-edge md:grid-cols-2 md:gap-x-14">{d.data?.subjects.map((s) => <li key={s.slug} className="flex items-center justify-between gap-4 border-b border-rule py-4"><span><span className="block text-lg font-semibold">{s.name}</span><span className="text-soft">{last(s.slug) ? `Last score ${last(s.slug)!.score}%` : "Not tried yet"}</span></span><Button kind="plain" size="sm" aria-label={`Start the ${s.name} check`} busy={busy === s.slug} disabled={!!busy} onClick={() => run(s.slug, async () => { const a = await api("/assessments", { body: { subject: s.slug } }); router.push(`/app/checks/${a.id}`); })}>Start</Button></li>)}</ul>
        <section className="mt-10 flex flex-wrap items-center justify-between gap-4 rounded-lg bg-desk p-5 sm:p-6"><div><h2>Practise an interview</h2><p className="mt-1 max-w-[56ch] text-soft">The Interview Coach asks one question at a time on Python, SQL, analytics, AI or software engineering, and tells you what was missing. This uses credits.</p></div><Button busy={busy === "interview"} onClick={interview}>Start an interview</Button></section>
        <section className="mt-12"><h2 className="mb-4">Your results</h2>{d.data?.history.length ? <ul className="divide-y divide-rule border-y border-rule">{d.data.history.map((h) => <li key={h.id}><Link href={`/app/checks/${h.id}`} className="grid grid-cols-[1fr_auto] items-center gap-x-6 py-3 hover:bg-desk sm:grid-cols-[12rem_1fr_4rem_9rem]"><span className="font-medium">{h.subject_name}</span><span aria-hidden className="hidden h-2 rounded-full bg-rule sm:block"><span className="block h-2 rounded-full bg-pen" style={{ width: `${h.score}%` }} /></span><span className="text-right font-semibold tabular-nums">{h.score}%</span><span className="text-right text-base text-soft max-sm:hidden">{dateTime(h.submitted_at)}</span></Link></li>)}</ul> : <Empty title="No results yet">Finish a check and your score and answers are saved here.</Empty>}</section>
      </Load>
    </Page>
  );
}
