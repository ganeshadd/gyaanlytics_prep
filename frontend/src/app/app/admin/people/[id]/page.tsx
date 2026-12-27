"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Button, Load, Notice, Pick, Table, Tag, Text, useAction } from "@/components/ui";
import { api, date, dateTime, num, rupees, useApi, useMe, type Plan } from "@/lib/api";

type P = { id: string; name: string; email: string; mobile: string | null; status: string; account_type: string; verified: boolean; two_step: boolean; admin_role: string | null; created_at: string; last_seen_at: string | null; credits: { balance: number; allowance: number }; usage_30_days: { replies: number; credits: number }; plan: { name: string; status: string; period_end: string | null; source: string } | null; suspended_plan: boolean; plans: { name: string; status: string; source: string; start: string; end: string | null }[]; payments: { id: string; plan: string; amount_paise: number; status: string; invoice: string | null; date: string }[] | null; workspaces: { name: string; role: string; seat: boolean }[]; notes: { id: string; by: string; body: string; at: string }[]; tickets: { id: string; subject: string; status: string; at: string }[]; history: { at: string; by: string; action: string }[]; can: string[] };

// [action, label, what it does, extra field, danger]
const ACTIONS: [string, string, string, string?, boolean?][] = [
  ["verify_email", "Confirm their email", "For someone whose confirmation email never arrives."],
  ["resend_verification", "Send the confirmation email again", "A new link replaces the old one."],
  ["logout_everywhere", "Log them out everywhere", "For a lost phone or a shared computer."],
  ["reset_two_step", "Turn off two-step login", "For a lost phone. Check it's really them first.", undefined, true],
  ["change_email", "Change their login email", "Both addresses are told.", "email"],
  ["grant_plan", "Give a free plan", "For pilots, scholarships and apologies. It ends by itself.", "plan"],
  ["extend", "Extend their plan", "Adds days to a paid plan.", "days"],
  ["adjust_credits", "Add or remove credits", "Use a minus sign to remove.", "credits"],
  ["suspend_plan", "Pause their plan", "They keep their account but lose the plan until it's restored."],
  ["restore_plan", "Restore their paused plan", ""],
  ["end_plan", "End their plan now", "They move to Free. To return money, refund the payment instead.", undefined, true],
  ["set_admin_role", "Change administrator role", "Owner: everything. Finance: payments, approvals, invoices, and plans and credits for people and workspaces. Support: help requests, reports and account help, with no payments. The new role applies at their next login.", "role"],
  ["suspend", "Suspend the account", "They're logged out and can't log in.", undefined, true],
  ["restore", "Restore the account", ""],
  ["delete_account", "Delete the account", "For a deletion request. Chats, documents and progress are erased for good. Payment records stay, without their name.", "confirm", true],
];

const Fact = ({ k, children }: { k: string; children: ReactNode }) => <div><dt className="text-soft">{k}</dt><dd>{children}</dd></div>;

export default function Person() {
  const { id } = useParams<{ id: string }>(), p = useApi<P>(`/admin/users/${id}`), plans = useApi<Plan[]>("/subscriptions/plans"), me = useMe(), { busy, run } = useAction();
  const [action, setAction] = useState("verify_email"), [f, setF] = useState({ reason: "", plan: "pro", days: "30", credits: "500", email: "", role: "support", confirm: "" }), [note, setNote] = useState("");
  const d = p.data, allowed = ACTIONS.filter(([a]) => d && d.can.includes(a)).filter(([a]) => {
    if (!d) return false;
    if (a === "verify_email" || a === "resend_verification") return !d.verified;
    if (a === "reset_two_step") return d.two_step;
    if (a === "suspend") return d.status === "active" && d.id !== me.data?.id;
    if (a === "restore") return d.status === "suspended";
    if (a === "restore_plan") return d.suspended_plan;
    if (a === "extend" || a === "end_plan") return !!d.plan?.period_end;
    if (a === "suspend_plan") return !!d.plan;
    if (a === "set_admin_role" || a === "delete_account") return d.id !== me.data?.id;
    return true;
  }), chosen = allowed.find(([a]) => a === action) ?? allowed[0];
  const submit = () => run("act", async () => {
    const [a, , , extra] = chosen;
    const body: Record<string, unknown> = { action: a, reason: f.reason };
    if (extra === "plan") Object.assign(body, { plan: f.plan, days: Number(f.days) });
    if (extra === "days") body.days = Number(f.days);
    if (extra === "credits") body.credits = Number(f.credits);
    if (extra === "email") body.email = f.email;
    if (extra === "role") body.role = f.role;
    if (extra === "confirm") body.confirm = f.confirm;
    await api(`/admin/users/${id}/actions`, { body });
    setF({ ...f, reason: "", confirm: "" });
    if (a === "delete_account") window.location.assign("/app/admin/people"); else await p.mutate();
  }, "Done");
  return <Load of={p}>{d && <>
    <Link href="/app/admin/people" className="text-pen hover:underline">All people</Link>
    <div className="mt-1 mb-7 flex flex-wrap items-center gap-3"><h1>{d.name}</h1>{d.admin_role && <Tag tone="pen">{{ owner: "Owner", finance: "Finance", support: "Support" }[d.admin_role] ?? d.admin_role}</Tag>}{d.status === "suspended" && <Tag tone="bad">Suspended</Tag>}{!d.verified && <Tag>Email not confirmed</Tag>}</div>
    <div className="grid grid-cols-1 gap-x-12 gap-y-10 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="min-w-0 space-y-10">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 md:grid-cols-3">
          <Fact k="Email"><span className="break-all">{d.email}</span></Fact><Fact k="Mobile">{d.mobile ?? "Not given"}</Fact><Fact k="Joined">{date(d.created_at)}</Fact>
          <Fact k="Last active">{d.last_seen_at ? dateTime(d.last_seen_at) : "Not logged in yet"}</Fact><Fact k="Plan">{d.plan ? `${d.plan.name}${d.plan.period_end ? `, until ${date(d.plan.period_end)}` : ""}${d.plan.source === "promotion" ? " (given free)" : ""}` : "None"}</Fact>
          <Fact k="Credits">{num(d.credits.balance)} of {num(d.credits.allowance)}</Fact><Fact k="Last 30 days">{num(d.usage_30_days.replies)} replies, {num(d.usage_30_days.credits)} credits</Fact>
          <Fact k="Two-step login">{d.two_step ? "On" : "Off"}</Fact><Fact k="Workspaces">{d.workspaces.length ? d.workspaces.map((w) => `${w.name} (${w.role})`).join(", ") : "None"}</Fact>
        </dl>
        {d.payments && <section><h2 className="mb-3">Payments</h2>{d.payments.length ? <Table label="Payments" head={["Date", "Plan", "Amount", "Result", "Invoice"]}>{d.payments.map((x) => <tr key={x.id}><td>{date(x.date)}</td><td>{x.plan}</td><td className="tabular-nums">{rupees(x.amount_paise)}</td><td><Tag tone={x.status === "paid" ? "good" : x.status === "refunded" ? "plain" : "bad"}>{x.status}</Tag></td><td>{x.invoice && <Link className="text-pen hover:underline" href={`/app/admin/payments?invoice=${x.id}`}>{x.invoice}</Link>}</td></tr>)}</Table> : <p className="text-soft">No payments.</p>}</section>}
        <section><h2 className="mb-3">Plan history</h2><ul className="divide-y divide-rule border-y border-rule">{d.plans.map((x, i) => <li key={i} className="flex flex-wrap justify-between gap-3 py-2"><span>{x.name} <span className="text-soft">({x.source === "promotion" ? "given free" : x.source})</span></span><span className="text-soft">{date(x.start)}{x.end ? ` to ${date(x.end)}` : ""}, {x.status}</span></li>)}</ul></section>
        {d.tickets.length > 0 && <section><h2 className="mb-3">Help requests</h2><ul>{d.tickets.map((t) => <li key={t.id}><Link className="text-pen hover:underline" href={`/app/admin/support?ticket=${t.id}`}>{t.subject}</Link> <span className="text-soft">{t.status}, {date(t.at)}</span></li>)}</ul></section>}
        <section><h2 className="mb-3">History</h2><ul className="space-y-1 text-base">{d.history.map((h, i) => <li key={i}><span className="text-soft">{dateTime(h.at)}</span> {h.by}: <span className="code">{h.action}</span></li>)}</ul></section>
      </div>
      <aside className="space-y-8">
        <section className="rounded-lg bg-desk p-5"><h2 className="mb-4">Handle a special case</h2>
          {allowed.length === 0 ? <p className="text-soft">Nothing to do here with your role.</p> : <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <Pick label="What do you need to do?" value={chosen[0]} onChange={(e) => setAction(e.target.value)}>{allowed.map(([a, l]) => <option key={a} value={a}>{l}</option>)}</Pick>
            {chosen[2] && <p className="text-base text-soft">{chosen[2]}</p>}
            {chosen[3] === "plan" && <><Pick label="Plan" value={f.plan} onChange={(e) => setF({ ...f, plan: e.target.value })}>{plans.data?.filter((x) => x.audience === "b2c" && x.price_paise).map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}</Pick><Text label="Days" type="number" min={1} max={366} required value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></>}
            {chosen[3] === "days" && <Text label="Days to add" type="number" min={1} max={366} required value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} />}
            {chosen[3] === "credits" && <Text label="Credits" type="number" required value={f.credits} onChange={(e) => setF({ ...f, credits: e.target.value })} />}
            {chosen[3] === "email" && <Text label="New email address" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}
            {chosen[3] === "role" && <Pick label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="support">Support</option><option value="finance">Finance</option><option value="owner">Owner</option><option value="none">Not an administrator</option></Pick>}
            {chosen[3] === "confirm" && <Text label="Type their email address to confirm" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} />}
            <Text label="Reason" required minLength={3} maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} hint="Saved in the audit trail." />
            <Button type="submit" kind={chosen[4] ? "danger" : "main"} busy={busy === "act"}>{chosen[1]}</Button></form>}
        </section>
        <section><h2 className="mb-2">Notes</h2><p className="mb-3 text-base text-soft">Only staff see these. Record special arrangements here.</p>
          <form className="mb-4 flex items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run("note", async () => { await api(`/admin/users/${id}/notes`, { body: { body: note } }); await p.mutate(); })) setNote(""); }}><Text label="Add a note" wrap="flex-1" required minLength={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /><Button type="submit" kind="plain" busy={busy === "note"}>Save</Button></form>
          {d.notes.length ? <ul className="space-y-3">{d.notes.map((n) => <li key={n.id} className="border-l-2 border-margin pl-3"><p className="whitespace-pre-line">{n.body}</p><p className="text-base text-soft">{n.by}, {dateTime(n.at)}</p></li>)}</ul> : <p className="text-soft">No notes yet.</p>}</section>
        {d.status === "suspended" && <Notice tone="warn">This account is suspended. Restore it from the list above.</Notice>}
      </aside>
    </div></>}</Load>;
}
