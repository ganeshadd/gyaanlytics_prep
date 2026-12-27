"use client";
import { date, rupees, useApi, api, refresh, type Plan } from "@/lib/api";
import { useCheckout } from "./checkout";
import { OfferBanner } from "./offers";
import { PlanTable } from "./site";
import { Button, LinkButton, Load, Notice, Table, Tag, useAction } from "./ui";

type Data = { subscription: { plan: Plan; status: string; period_end: string | null; cancel_at_period_end: boolean; next_plan: Plan | null; credits_refresh_at: string; can_renew: boolean; source: string } | null; payments: { id: string; plan: string; amount_paise: number; status: string; created_at: string; failure_reason: string | null; reference: string | null }[] };

/** Personal plans, or a workspace's when `org` is set. */
export function SubscriptionPanel({ org = "" }: { org?: string }) {
  const plans = useApi<Plan[]>("/subscriptions/plans"), mine = useApi<Data>(`/subscriptions/me${org ? `?organization_id=${org}` : ""}`);
  const { choose, dialogs, busy } = useCheckout(org), act = useAction();
  const s = mine.data?.subscription, paid = !!s?.period_end;
  const change = (path: string, done: string) => act.run(path, async () => { await api(`/subscriptions/${path}`, { body: { organization_id: org } }); await refresh("/subscriptions"); }, done);
  return (
    <Load of={mine}><Load of={plans}>
      <div className="mb-8">{!s ? <Notice>This workspace has no plan yet. Choose a number of seats to start.</Notice> :
        <Notice tone={s.status === "grace" ? "warn" : "info"} action={paid ? <div className="flex flex-wrap gap-2">{s.can_renew && <Button size="sm" busy={busy === (s.next_plan ?? s.plan).code} onClick={() => choose(s.next_plan ?? s.plan)}>Renew {(s.next_plan ?? s.plan).name}</Button>}{s.source !== "promotion" && (s.cancel_at_period_end || s.next_plan ? <Button size="sm" kind="plain" busy={!!act.busy} onClick={() => change("resume", "Your plan stays as it is")}>Undo the change</Button> : <Button size="sm" kind="plain" busy={!!act.busy} onClick={() => change("cancel", "Plan cancelled. You keep access until it ends")}>Cancel plan</Button>)}</div> : undefined}>
          <b>You're on {s.plan.name}.</b> {!paid ? "It's free and has no end date." : s.status === "grace" ? `It ended on ${date(s.period_end!)}. Renew now to keep access.` : s.cancel_at_period_end ? `It ends on ${date(s.period_end!)} and won't be renewed.` : s.next_plan ? `It changes to ${s.next_plan.name} after ${date(s.period_end!)}.` : `It runs until ${date(s.period_end!)}.`}</Notice>}</div>
      {dialogs}
      <OfferBanner audience={org ? "b2b" : "b2c"} onUse={(c) => { const p = (plans.data ?? []).find((x) => x.audience === (org ? "b2b" : "b2c") && x.price_paise > 0 && x.code !== s?.plan.code); if (p) choose(p, c); }} />
      <PlanTable plans={(plans.data ?? []).filter((p) => p.audience === (org ? "b2b" : "b2c"))} action={(p) => p.code === s?.plan.code ? <Tag tone="pen">Your plan</Tag> : !p.price_paise ? null : p.code === s?.next_plan?.code ? <Tag>Starts next</Tag> : <Button kind={!paid && p.code === "pro" ? "main" : "plain"} busy={busy === p.code} disabled={!!busy} onClick={() => choose(p)}>{paid && p.tier < s!.plan.tier ? "Move to this" : `Choose ${p.name}`}</Button>} />
      {!!mine.data?.payments.length && <section className="mt-12"><h2 className="mb-4">Payments</h2><Table label="Payments" head={["Date", "Plan", "Amount", "Result", ""]}>{mine.data.payments.map((p) => <tr key={p.id}><td>{date(p.created_at)}</td><td>{p.plan}</td><td className="tabular-nums">{rupees(p.amount_paise)}</td><td><Tag tone={p.status === "paid" ? "good" : ["failed", "rejected"].includes(p.status) ? "bad" : p.status === "claimed" ? "warn" : "plain"}>{{ paid: "Paid", failed: "Failed", refunded: "Refunded", claimed: "Waiting for approval", rejected: "Not accepted", expired: "Abandoned" }[p.status] ?? p.status}</Tag>{p.reference && <span className="ml-2 text-base text-soft">Ref {p.reference}</span>}{p.failure_reason && <span className="ml-2 text-base text-soft">{p.failure_reason}</span>}</td><td className="text-right">{["paid", "refunded"].includes(p.status) && <LinkButton kind="quiet" size="sm" href={`/app/receipt/${p.id}`} aria-label={`Receipt for ${p.plan}, ${date(p.created_at)}`}>Receipt</LinkButton>}</td></tr>)}</Table></section>}
    </Load></Load>
  );
}
