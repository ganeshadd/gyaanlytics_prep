"use client";
import { DayBars, fillDays, LinkButton, Load, Meter, Page, RankBars } from "@/components/ui";
import { validityLine } from "@/components/validity";
import { date, num, useApi, useMe } from "@/lib/api";

type Data = { balance: number; allowance: number; refill_at: string | null; daily: { day: string; credits: number }[]; assistants: { name: string; credits: number }[] };
export default function Usage() {
  const u = useApi<Data>("/usage/me"), d = u.data, me = useMe().data, p = me?.plan, line = validityLine(p), seats = me?.organizations.filter((o) => o.has_seat && o.plan) ?? [];
  const tone = { plain: "text-soft", warn: "text-warn font-semibold", bad: "text-wrong font-semibold" };
  return <Page title="Plan and credits" action={<LinkButton href="/app/plans" kind="plain">See plans</LinkButton>}><Load of={u}>{d && <>
    <div className="mb-12 grid gap-4 md:grid-cols-2">
      <section className="rounded-lg bg-desk p-5 sm:p-6"><h2 className="mb-3 text-lg">Your plan</h2><p className="text-3xl font-bold">{p?.name ?? "No plan"}</p>
        <p className={`mt-1 text-lg ${tone[line.tone]}`}>{line.text}</p>
        {p?.valid_until && p.days_left !== null && p.state !== "grace" && <p className="mt-1 text-soft">{p.days_left === 1 ? "1 day" : `${num(p.days_left)} days`} left{p.source === "promotion" ? ". Given by our team, so it isn't renewed" : p.state === "ending" ? ". It won't renew" : ". We'll remind you before it ends; nothing is charged by itself"}.</p>}
        {(p?.state === "renew_soon" || p?.state === "grace") && <div className="mt-4"><LinkButton href="/app/plans">Renew {p.name}</LinkButton></div>}
        {seats.map((o) => <p key={o.id} className="mt-4 border-t border-rule pt-3">Seat from <b>{o.name}</b> ({o.plan!.name}): <span className={tone[validityLine(o.plan).tone]}>{validityLine(o.plan).text.charAt(0).toLowerCase() + validityLine(o.plan).text.slice(1)}</span>. Assistants your {o.kind === "trainer" ? "trainer" : "college"} gives you use its credits, not yours.</p>)}
      </section>
      <section className="rounded-lg bg-desk p-5 sm:p-6"><h2 className="mb-3 text-lg">Credits</h2><p className="text-5xl font-bold tabular-nums">{num(d.balance)}</p><p className="mt-1 mb-4 text-lg text-soft">left of {num(d.allowance)}{d.refill_at && `. Refills to ${num(d.allowance)} on ${date(d.refill_at)}`}</p><Meter value={d.balance} max={d.allowance} label="Credits left" /><p className="mt-3 text-sm text-soft">Unused credits don&apos;t carry over to the next month. A reply costs a few credits, depending on its length.</p></section>
    </div>
    <div className="grid grid-cols-1 gap-12 lg:grid-cols-[1.5fr_1fr]"><section><h2 className="mb-3">Credits used each day</h2><DayBars name="credits" data={fillDays(d.daily.map((x) => ({ day: x.day, value: x.credits })), 30)} /></section><section><h2 className="mb-5">By assistant, last 30 days</h2><RankBars unit="credits" rows={d.assistants.map((a) => ({ name: a.name, value: a.credits }))} /></section></div>
    <p className="mt-10 max-w-[65ch] text-soft">This includes replies paid for by a workspace. Those don't reduce your own credits. Lessons and checks are always free.</p></>}</Load></Page>;
}
