"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Button, Load, Pick, Table, Tag, Text, useAction } from "@/components/ui";
import { api, date, dateTime, num, rupees, useApi, type Validity } from "@/lib/api";
import { validityTag } from "@/components/validity";

type D = { id: string; name: string; kind: string; billing_name: string | null; gstin: string | null; created_at: string; members: number; seats_used: number;
  plan: ({ name: string; code: string; seats: number; status: string } & Validity) | null; credits: { balance: number; allowance: number }; suspended_plan: boolean;
  plans: { name: string; status: string; source: string; start: string; end: string | null }[]; admins: { id: string; name: string; email: string }[];
  payments: { id: string; plan: string; amount_paise: number; status: string; invoice: string | null; date: string }[] | null; offer: { code: string; name: string; seats: number }[];
  history: { at: string; by: string; action: string }[] };

// [action, label, explanation, extra field, dangerous]
const ACTIONS: [string, string, string, string | undefined, boolean?][] = [
  ["grant_plan", "Give a plan", "For pilots, scholarships or a deal agreed outside the app. It ends on its own and isn't renewed.", "plan"],
  ["extend", "Extend the plan", "Adds days to the end date, for example after an outage or when exams move. The admins are told the new date.", "days"],
  ["adjust_credits", "Add or remove credits", "A negative number removes credits. The workspace's admins are told when credits are added.", "credits"],
  ["suspend_plan", "Pause the plan", "Members lose access until you restore it. Nothing is deleted.", undefined, true],
  ["restore_plan", "Restore the paused plan", "Access comes back with the same end date.", undefined],
  ["end_plan", "End the plan now", "Access stops today. Refund any payment separately from Payments.", undefined, true],
];

function Fact({ k, children }: { k: string; children: ReactNode }) { return <div><dt className="text-base text-soft">{k}</dt><dd className="font-medium">{children}</dd></div>; }

export default function Workspace() {
  const { id } = useParams<{ id: string }>(), w = useApi<D>(`/admin/workspaces/${id}`), { busy, run } = useAction();
  const [action, setAction] = useState("extend"), [f, setF] = useState({ reason: "", plan: "", days: "30", credits: "5000" });
  const d = w.data, allowed = ACTIONS.filter(([a]) => {
    if (!d) return false;
    if (a === "extend" || a === "end_plan") return !!d.plan?.valid_until;
    if (a === "suspend_plan") return !!d.plan;
    if (a === "restore_plan") return d.suspended_plan;
    return true;
  }), chosen = allowed.find(([a]) => a === action) ?? allowed[0];
  const submit = () => run("act", async () => {
    const [a, , , extra] = chosen, body: Record<string, unknown> = { action: a, reason: f.reason };
    if (extra === "plan") Object.assign(body, { plan: f.plan || d!.offer[0]?.code, days: Number(f.days) });
    if (extra === "days") body.days = Number(f.days);
    if (extra === "credits") body.credits = Number(f.credits);
    await api(`/admin/workspaces/${id}/actions`, { body });
    setF({ ...f, reason: "" }); await w.mutate();
  }, "Done");
  return <Load of={w}>{d && <>
    <Link href="/app/admin/workspaces" className="text-pen hover:underline">All workspaces</Link>
    <div className="mt-1 mb-7 flex flex-wrap items-center gap-3"><h1>{d.name}</h1>{validityTag(d.plan)}</div>
    <div className="grid grid-cols-1 gap-x-12 gap-y-10 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="min-w-0 space-y-10">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 md:grid-cols-3">
          <Fact k="Plan">{d.plan ? `${d.plan.name}${d.plan.source === "promotion" ? " (given free)" : ""}` : "None"}</Fact>
          <Fact k="Valid until">{d.plan?.valid_until ? `${date(d.plan.valid_until)}, ${d.plan.days_left === 1 ? "1 day" : `${d.plan.days_left} days`} left` : d.plan ? "No end date" : "No plan"}</Fact>
          <Fact k="Seats">{d.seats_used} used{d.plan ? ` of ${d.plan.seats}` : ""}</Fact>
          <Fact k="Credits">{num(d.credits.balance)} of {num(d.credits.allowance)}</Fact><Fact k="Members">{num(d.members)}</Fact><Fact k="Created">{date(d.created_at)}</Fact>
          <Fact k="Invoice name">{d.billing_name ?? d.name}</Fact><Fact k="GSTIN">{d.gstin ?? "Not given"}</Fact><Fact k="Type">{d.kind === "trainer" ? "Trainer" : "Institution"}</Fact>
        </dl>
        <section><h2 className="mb-3">Admins</h2>{d.admins.length ? <ul>{d.admins.map((a) => <li key={a.id}><Link className="text-pen hover:underline" href={`/app/admin/people/${a.id}`}>{a.name}</Link> <span className="text-soft">{a.email}</span></li>)}</ul> : <p className="text-soft">No admins.</p>}</section>
        {d.payments && <section><h2 className="mb-3">Payments</h2>{d.payments.length ? <Table label="Payments" head={["Date", "Plan", "Amount", "Result", "Invoice"]}>{d.payments.map((x) => <tr key={x.id}><td>{date(x.date)}</td><td>{x.plan}</td><td className="tabular-nums">{rupees(x.amount_paise)}</td><td><Tag tone={x.status === "paid" ? "good" : x.status === "claimed" ? "warn" : "plain"}>{x.status}</Tag></td><td>{x.invoice ? <Link className="text-pen hover:underline" href={`/app/admin/payments?invoice=${x.id}`}>{x.invoice}</Link> : ""}</td></tr>)}</Table> : <p className="text-soft">No payments yet.</p>}</section>}
        <section><h2 className="mb-3">Plan history</h2>{d.plans.length ? <ul className="divide-y divide-rule border-y border-rule">{d.plans.map((x, i) => <li key={i} className="flex flex-wrap justify-between gap-3 py-2"><span>{x.name} <span className="text-soft">({x.source === "promotion" ? "given free" : x.source})</span></span><span className="text-soft">{date(x.start)}{x.end ? ` to ${date(x.end)}` : ""}, {x.status}</span></li>)}</ul> : <p className="text-soft">No plans yet.</p>}</section>
        <section><h2 className="mb-3">History</h2>{d.history.length ? <ul className="space-y-1 text-base">{d.history.map((h, i) => <li key={i}><span className="text-soft">{dateTime(h.at)}</span> {h.by}: <span className="code">{h.action}</span></li>)}</ul> : <p className="text-soft">Nothing yet.</p>}</section>
      </div>
      <aside><section className="rounded-lg bg-desk p-5"><h2 className="mb-4">Handle a special case</h2>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <Pick label="What do you need to do?" value={chosen[0]} onChange={(e) => setAction(e.target.value)}>{allowed.map(([a, l]) => <option key={a} value={a}>{l}</option>)}</Pick>
          <p className="text-base text-soft">{chosen[2]}</p>
          {chosen[3] === "plan" && <><Pick label="Plan" value={f.plan || d.offer[0]?.code} onChange={(e) => setF({ ...f, plan: e.target.value })}>{d.offer.map((x) => <option key={x.code} value={x.code}>{x.name} ({x.seats} seats)</option>)}</Pick><Text label="Days" type="number" min={1} max={730} required value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></>}
          {chosen[3] === "days" && <Text label="Days to add" type="number" min={1} max={730} required value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} />}
          {chosen[3] === "credits" && <Text label="Credits" type="number" required value={f.credits} onChange={(e) => setF({ ...f, credits: e.target.value })} />}
          <Text label="Reason" required minLength={3} maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} hint="Saved in the audit trail." />
          <Button type="submit" kind={chosen[4] ? "danger" : "main"} busy={busy === "act"}>{chosen[1]}</Button>
        </form></section></aside>
    </div></>}</Load>;
}
