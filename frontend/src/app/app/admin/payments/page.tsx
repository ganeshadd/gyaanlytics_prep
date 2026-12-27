"use client";
import { Check, Copy, Download, Plus, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { InvoiceView, type Invoice } from "@/components/invoice";
import { useCopy } from "@/components/markdown";
import { Button, Dialog, Empty, Field, Load, Notice, Table, Tag, Text, useAction } from "@/components/ui";
import { api, date, dateTime, rupees, useApi, useMe } from "@/lib/api";

type Setup = { mode: "sandbox" | "test" | "live" | "none"; ready: boolean; key_id: string; has_key_secret: boolean; has_webhook_secret: boolean; managed_by_server: boolean; webhook_url: string; events: string[]; last_webhook_at: string | null };
type P = { id: string; plan: string; who: string; amount_paise: number; status: string; provider_payment_id: string | null; provider: string; reference: string | null; failure_reason: string | null; created_at: string };
type Claim = { id: string; plan: string; who: string; email: string | null; amount_paise: number; reference: string; link: string; buyer: string; created_at: string; coupon: boolean; discount_paise: number };
type L = { id: string; label: string; url: string; instructions: string; plan_codes: string[]; position: number; is_enabled: boolean; payments: number };
type PlanRow = { code: string; name: string; price_paise: number };
const STATUS: Record<string, [string, "good" | "bad" | "warn" | "plain"]> = { paid: ["Paid", "good"], failed: ["Failed", "bad"], refunded: ["Refunded", "plain"], created: ["Not finished", "plain"], expired: ["Abandoned", "plain"], claimed: ["Waiting for approval", "warn"], rejected: ["Not accepted", "bad"] };

function Claims({ reload }: { reload: () => void }) {
  const c = useApi<Claim[]>("/admin/payments/claims"), { busy, run } = useAction(), [no, setNo] = useState<Claim | null>(null), [reason, setReason] = useState("");
  if (!c.data?.length) return null;
  return <section className="mb-12 rounded-lg border-2 border-warn p-5 sm:p-6">
    <h2>Waiting for approval</h2>
    <p className="mt-1 mb-5 max-w-[70ch] text-soft">These people paid through a payment link. Check that the amount arrived with this reference in your bank or UPI app before approving. Approving starts the plan and issues the invoice.</p>
    <ul className="grid gap-3">{c.data.map((x) => <li key={x.id} className="flex flex-wrap items-center justify-between gap-4 rounded-md bg-desk p-4">
      <div><p className="font-semibold">{rupees(x.amount_paise)} for {x.plan}{x.coupon && <span className="font-normal text-soft">, after a {rupees(x.discount_paise)} coupon</span>}</p>
        <p>{x.who}{x.email && x.who !== x.email ? `, ${x.email}` : ""}</p><p className="text-soft">Reference <b className="code text-ink">{x.reference}</b> through {x.link}, {dateTime(x.created_at)}</p></div>
      <div className="flex gap-2"><Button busy={busy === `a${x.id}`} onClick={() => run(`a${x.id}`, async () => { await api(`/admin/payments/${x.id}/approve`, { method: "POST" }); await c.mutate(); reload(); }, "Approved. The plan has started")}><Check />Approve</Button><Button kind="plain" onClick={() => setNo(x)}>Reject</Button></div></li>)}</ul>
    <Dialog open={!!no} onClose={() => setNo(null)} title="Reject this payment?"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("rej", async () => { await api(`/admin/payments/${no!.id}/reject`, { body: { reason } }); await c.mutate(); reload(); }, "Rejected. They've been told why")) { setNo(null); setReason(""); } }}>
      <p className="text-soft">{no?.who} is told the reason, and any coupon they used is freed.</p><Text label="Reason they'll see" required minLength={5} placeholder="No payment with this reference has arrived." value={reason} onChange={(e) => setReason(e.target.value)} /><Button type="submit" kind="danger" busy={busy === "rej"}>Reject</Button></form></Dialog>
  </section>;
}

function Links() {
  const l = useApi<L[]>("/admin/payment-links"), plans = useApi<PlanRow[]>("/admin/plans"), { busy, run } = useAction(), [f, setF] = useState<L | null>(null);
  const paid = (plans.data ?? []).filter((p) => p.price_paise > 0);
  const save = () => run("save", async () => { const { id, payments, ...body } = f!; await api(`/admin/payment-links/${id}`, { method: "PUT", body }); setF(null); await l.mutate(); }, "Payment link saved");
  return <section className="mb-12">
    <div className="mb-1 flex flex-wrap items-center justify-between gap-4"><h2>Payment links</h2><Button kind="plain" onClick={() => setF({ id: "new", label: "", url: "", instructions: "", plan_codes: [], position: (l.data?.length ?? 0) + 1, is_enabled: true, payments: 0 })}><Plus />Add a link</Button></div>
    <p className="mb-5 max-w-[70ch] text-soft">Other ways to pay, shown at checkout under the card payment: a UPI link, a Razorpay payment page, a bank transfer page. After paying, people enter their reference, and Finance or an owner approves it above.</p>
    <Load of={l}>{l.data?.length ? <ul className="grid gap-3">{l.data.map((x) => <li key={x.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-desk p-4">
      <div className="min-w-0"><p className="font-semibold">{x.label} {!x.is_enabled && <Tag>Off</Tag>}</p><p className="code truncate text-soft">{x.url}</p><p className="text-sm text-soft">{x.plan_codes.length ? `For ${x.plan_codes.map((c) => paid.find((p) => p.code === c)?.name ?? c).join(", ")}` : "For every paid plan"}, {x.payments === 1 ? "1 approved payment" : `${x.payments} approved payments`}</p></div>
      <div className="flex gap-2"><Button kind="plain" size="sm" onClick={() => setF(x)}>Edit</Button><Button kind="quiet" size="icon" aria-label={`Remove ${x.label}`} onClick={() => { if (confirm(`Remove ${x.label}?`)) run(`d${x.id}`, async () => { await api(`/admin/payment-links/${x.id}`, { method: "DELETE" }); await l.mutate(); }, "Link removed"); }}><Trash2 /></Button></div></li>)}</ul>
      : <p className="text-soft">No links yet. Only card and UPI payment through Razorpay is offered.</p>}</Load>
    <Dialog open={!!f} onClose={() => setF(null)} title={f?.id === "new" ? "Add a payment link" : `Edit ${f?.label}`} wide>{f && <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <Text label="Name people see" required maxLength={60} placeholder="Pay by UPI" value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
      <Text label="Link" required maxLength={500} placeholder="upi://pay?pa=you@bank or https://rzp.io/l/..." value={f.url} onChange={(e) => setF({ ...f, url: e.target.value.trim() })} hint="https:// pages, or a UPI link starting upi://pay?pa=" />
      <Field label="Instructions" hint="Say what to pay and which reference to enter afterwards." className="sm:col-span-2">{(p) => <textarea {...p} rows={3} maxLength={500} className="field" value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} />}</Field>
      <fieldset className="sm:col-span-2"><legend className="mb-2 font-semibold">Plans it's offered for</legend><div className="flex flex-wrap gap-x-5 gap-y-2">{paid.map((p) => <label key={p.code} className="flex items-center gap-2"><input type="checkbox" className="size-5 accent-pen" checked={f.plan_codes.includes(p.code)} onChange={(e) => setF({ ...f, plan_codes: e.target.checked ? [...f.plan_codes, p.code] : f.plan_codes.filter((c) => c !== p.code) })} />{p.name}</label>)}</div><p className="mt-1 text-sm text-soft">Tick none to offer it for every paid plan.</p></fieldset>
      <Text label="Order" type="number" min={0} max={999} value={f.position} onChange={(e) => setF({ ...f, position: Number(e.target.value) })} />
      <label className="flex items-center gap-3 self-end pb-3"><input type="checkbox" className="size-5 accent-pen" checked={f.is_enabled} onChange={(e) => setF({ ...f, is_enabled: e.target.checked })} />Show at checkout</label>
      <div className="sm:col-span-2"><Button type="submit" busy={busy === "save"}>Save link</Button></div>
    </form>}</Dialog>
  </section>;
}

function CopyField({ label, value }: { label: string; value: string }) {
  const { copied, copy } = useCopy();
  return <div><p className="mb-1 font-semibold">{label}</p><div className="flex items-center gap-2"><code className="code min-w-0 flex-1 truncate rounded-md bg-page px-3 py-2">{value}</code><Button kind="plain" size="sm" onClick={() => copy(value)}>{copied ? <><Check />Copied</> : <><Copy />Copy</>}</Button></div></div>;
}

function SetupPanel() {
  const s = useApi<Setup>("/admin/payments/setup"), { busy, run } = useAction(), [f, setF] = useState({ key_id: "", key_secret: "", webhook_secret: "" }), [check, setCheck] = useState<{ ok: boolean; message: string } | null>(null);
  useEffect(() => { if (s.data) setF((x) => ({ ...x, key_id: s.data!.key_id })); }, [s.data?.key_id]); // eslint-disable-line
  const d = s.data, label = { sandbox: "Test payments, no real money", test: "Razorpay test mode", live: "Razorpay live mode, real money", none: "Not set up" };
  return <section className="mb-12 rounded-lg bg-desk p-5 sm:p-6"><Load of={s}>{d && <>
    <div className="mb-5 flex flex-wrap items-center justify-between gap-4"><div><h2>Payment setup</h2><p className="mt-1 text-soft">{label[d.mode]}{d.last_webhook_at && `. Last message from Razorpay ${dateTime(d.last_webhook_at)}`}</p></div><Tag tone={d.ready ? (d.mode === "live" ? "good" : "warn") : "bad"}>{d.ready ? (d.mode === "live" ? "Taking payments" : "Testing") : "Not ready"}</Tag></div>
    {d.mode === "sandbox" ? <Notice>This copy of the app uses test payments, so no keys are needed. On your live server, payments go through Razorpay and you add the keys here.</Notice> : <>
      <ol className="mb-6 list-decimal space-y-2 pl-5"><li>In Razorpay's dashboard, open <b>Account & Settings</b>, then <b>API keys</b>, and create a key. Use test mode first.</li><li>Paste the Key ID and Key Secret below.</li><li>Under <b>Webhooks</b>, add the address below, tick the three events, and choose a secret. Paste the same secret below.</li><li>Under <b>Payment capture</b>, turn on automatic capture.</li><li>Check the connection, then make a test payment.</li></ol>
      <div className="mb-6 grid gap-4 lg:grid-cols-2"><CopyField label="Webhook address" value={d.webhook_url} /><CopyField label="Events to tick" value={d.events.join(", ")} /></div>
      {d.managed_by_server ? <Notice>The keys are set in the server's .env file, so they can't be changed here.</Notice> :
        <form className="grid gap-4 lg:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run("save", async () => { await api("/admin/payments/setup", { method: "PUT", body: f }); setF({ ...f, key_secret: "", webhook_secret: "" }); setCheck(null); await s.mutate(); }, "Payment keys saved"); }}>
          <Text label="Key ID" placeholder="rzp_test_..." value={f.key_id} onChange={(e) => setF({ ...f, key_id: e.target.value.trim() })} />
          <Text label="Key Secret" type="password" autoComplete="off" value={f.key_secret} onChange={(e) => setF({ ...f, key_secret: e.target.value })} placeholder={d.has_key_secret ? "Saved. Type to replace" : ""} />
          <Text label="Webhook secret" type="password" autoComplete="off" value={f.webhook_secret} onChange={(e) => setF({ ...f, webhook_secret: e.target.value })} placeholder={d.has_webhook_secret ? "Saved. Type to replace" : ""} />
          <div className="flex flex-wrap gap-3 lg:col-span-3"><Button type="submit" busy={busy === "save"}>Save keys</Button><Button kind="plain" busy={busy === "check"} onClick={() => run("check", async () => setCheck(await api("/admin/payments/setup/check", { method: "POST" })))}>Check the connection</Button></div>
        </form>}
      {check && <div className="mt-4"><Notice tone={check.ok ? "good" : "bad"}>{check.message}</Notice></div>}
      <p className="mt-4 text-base text-soft">Secrets are stored encrypted and never shown again. If a webhook is ever missed, the app asks Razorpay directly within a few minutes, so paid plans still start.</p></>}
  </>}</Load></section>;
}

function Payments() {
  const pays = useApi<P[]>("/admin/payments"), search = useSearchParams(), { busy, run } = useAction(), owner = useMe().data?.admin_perms.includes("owner");
  const [refund, setRefund] = useState<P | null>(null), [reason, setReason] = useState(""), [inv, setInv] = useState<Invoice | null>(null);
  const today = new Date().toISOString().slice(0, 10), [range, setRange] = useState({ start: today.slice(0, 8) + "01", end: today });
  const open = (id: string) => run(id, async () => setInv(await api<Invoice>(`/admin/payments/${id}/invoice`)));
  useEffect(() => { const i = search.get("invoice"); if (i) open(i); }, []); // eslint-disable-line
  return <>
    <h1 className="mb-7">Payments</h1>
    <Claims reload={() => pays.mutate()} />
    {owner && <SetupPanel />}
    {owner && <Links />}
    <section className="mb-8 flex flex-wrap items-end gap-3"><Text label="From" type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} /><Text label="To" type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} />
      <a className="inline-flex min-h-11 items-center gap-2 rounded-md border border-edge px-4 font-semibold hover:bg-desk" href={`/api/admin/payments/export?start=${range.start}&end=${range.end}`} download><Download className="size-5" />Download for your accountant</a>
      <p className="w-full text-base text-soft">A spreadsheet of invoices in those dates, with taxable value, CGST, SGST and IGST.</p></section>
    <Load of={pays}>{pays.data?.length ? <Table label="Payments" head={["Date", "From", "Plan", "Amount", "Result", ""]}>{pays.data.map((p) => <tr key={p.id}><td>{date(p.created_at)}</td><td>{p.who}</td><td>{p.plan}</td><td className="tabular-nums">{rupees(p.amount_paise)}</td><td><Tag tone={(STATUS[p.status] ?? [p.status, "plain"])[1]}>{(STATUS[p.status] ?? [p.status])[0]}</Tag>{p.provider === "link" && <span className="block text-sm text-soft">By link{p.reference ? `, ref ${p.reference}` : ""}</span>}{p.status === "rejected" && p.failure_reason && <span className="block text-sm text-soft">{p.failure_reason}</span>}</td>
      <td className="text-right whitespace-nowrap">{["paid", "refunded"].includes(p.status) && <Button kind="quiet" size="sm" busy={busy === p.id} onClick={() => open(p.id)}>Invoice</Button>}{p.status === "paid" && <Button kind="quiet" size="sm" onClick={() => setRefund(p)}>Refund</Button>}</td></tr>)}</Table> : <Empty title="No payments yet" />}</Load>
    <Dialog open={!!inv} onClose={() => setInv(null)} title="Invoice" wide>{inv && <InvoiceView d={inv} />}</Dialog>
    <Dialog open={!!refund} onClose={() => setRefund(null)} title={`Refund ${refund ? rupees(refund.amount_paise) : ""}?`}><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("ref", async () => { await api(`/admin/payments/${refund!.id}/refund`, { body: { reason } }); await pays.mutate(); }, refund!.provider === "link" ? "Refund recorded and plan ended" : "Refund requested")) { setRefund(null); setReason(""); } }}><p className="text-soft">{refund?.provider === "link" ? `This was paid by link, so send ${refund ? rupees(refund.amount_paise) : ""} back to ${refund?.who} yourself, the same way they paid, before recording it here. Recording it ends the plan it paid for.` : `${refund?.who} gets the full amount back and the plan it paid for ends.`} A refund can't be undone. Ask your accountant whether you need to issue a credit note.</p><Text label="Reason" required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} /><Button type="submit" kind="danger" busy={busy === "ref"}>{refund?.provider === "link" ? "Record the refund" : `Refund ${refund ? rupees(refund.amount_paise) : ""}`}</Button></form></Dialog>
  </>;
}
export default function PaymentsPage() { return <Suspense><Payments /></Suspense>; }
