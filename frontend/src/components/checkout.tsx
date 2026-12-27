"use client";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError, refresh, rupees, type Plan } from "@/lib/api";
import { STATES } from "@/lib/states";
import { Button, Dialog, Notice, Pick, Spinner, Text, useAction, useToast } from "./ui";

type Order = { payment_id: string; order_id: string; provider: "razorpay" | "sandbox" | "coupon"; status: string; key_id: string; amount_paise: number; currency: string; plan: string; prefill: { name: string; email: string } };
type Buyer = { name: string; state: string; gstin: string };
type Quote = { kind: string; price_paise: number; credit_paise: number; discount_paise: number; coupon: { code: string; description: string } | null; amount_paise: number; gst_percent: number; gst_paise: number; buyer: Buyer; online: boolean; links: PayLink[] };
type PayLink = { id: string; label: string; url: string; instructions: string };

/** The UPI ID inside a upi://pay link, for people on a computer, where the link can't open an app. */
function upiId(url: string) { try { return url.startsWith("upi:") ? new URLSearchParams(url.split("?")[1]).get("pa") : null; } catch { return null; } }
declare global { interface Window { Razorpay?: new (o: object) => { open: () => void; on: (e: string, f: () => void) => void } } }

const loadRazorpay = () => new Promise<void>((ok, bad) => {
  if (window.Razorpay) return ok();
  const s = document.createElement("script");
  s.src = "https://checkout.razorpay.com/v1/checkout.js"; s.onload = () => ok(); s.onerror = () => bad(new ApiError(0, "razorpay", "Razorpay didn't load. Check your connection or ad blocker and try again."));
  document.head.append(s);
});

/** The browser never decides that a payment worked. It waits for the server, which waits for Razorpay's signed message. */
async function confirmed(id: string) {
  for (let i = 0; i < 40; i++) {
    const p = await api<{ status: string; failure_reason: string | null }>(`/payments/${id}`);
    if (p.status === "paid") return;
    if (p.status === "failed" && i > 2) throw new ApiError(402, "failed", `${p.failure_reason ?? "The payment didn't go through."} Nothing changed on your plan.`);
    await new Promise((r) => setTimeout(r, 1500));
  }
  throw new ApiError(202, "slow", "Your bank is taking longer than usual. Your plan starts as soon as the payment is confirmed, so don't pay again. We'll email you.");
}

export function useCheckout(org = "") {
  const toast = useToast(), { busy, run } = useAction();
  const [review, setReview] = useState<{ plan: Plan; quote: Quote } | null>(null), [sandbox, setSandbox] = useState<Order | null>(null), [waiting, setWaiting] = useState(false);
  const [code, setCode] = useState(""), [codeError, setCodeError] = useState(""), [buyer, setBuyer] = useState<Buyer>({ name: "", state: "", gstin: "" });
  const [via, setVia] = useState<string | null>(null), [ref, setRef] = useState("");
  const done = async (name: string) => { await refresh("/subscriptions", "/users/me", "/assistants", "/usage", "/organizations", "/documents", "/conversations"); toast(`${name} is active`); };
  const settle = async (o: Order) => { setWaiting(true); try { await confirmed(o.payment_id); await done(o.plan); } catch (e) { toast((e as Error).message, true); refresh("/subscriptions"); } finally { setWaiting(false); } };
  const getQuote = (plan: Plan, coupon: string) => api<Quote>("/subscriptions/quote", { body: { plan: plan.code, organization_id: org, coupon } });
  const choose = (plan: Plan, coupon = "") => run(plan.code, async () => {
    const quote = await getQuote(plan, coupon).catch((e) => { if (e instanceof ApiError && e.code === "coupon") return getQuote(plan, ""); throw e; });
    setCode(quote.coupon?.code ?? coupon); setCodeError(""); setBuyer(quote.buyer); setReview({ plan, quote }); setVia(quote.online ? null : quote.links[0]?.id ?? null); setRef("");
  });
  const apply = () => run("coupon", async () => {
    try { const quote = await getQuote(review!.plan, code); setReview({ ...review!, quote }); setCodeError(""); }
    catch (e) { if (e instanceof ApiError && e.code === "coupon") setCodeError(e.message); else throw e; }
  });
  const removeCode = () => run("coupon", async () => { setCode(""); setCodeError(""); setReview({ ...review!, quote: await getQuote(review!.plan, "") }); });
  const pay = () => run("pay", async () => {
    const o = await api<Order>("/subscriptions/checkout", { body: { plan: review!.plan.code, organization_id: org, coupon: review!.quote.coupon?.code ?? "", buyer } });
    setReview(null); // the dialog would sit above Razorpay's window
    if (o.provider === "coupon") return done(o.plan);
    if (o.provider === "sandbox") return setSandbox(o);
    await loadRazorpay();
    new window.Razorpay!({ key: o.key_id, order_id: o.order_id, amount: o.amount_paise, currency: o.currency, name: "Gyaanlytics AI", description: o.plan, prefill: o.prefill, theme: { color: "#2a37a8" }, handler: () => settle(o) }).open();
  });
  const claim = () => run("claim", async () => {
    await api("/subscriptions/claim", { body: { plan: review!.plan.code, organization_id: org, coupon: review!.quote.coupon?.code ?? "", buyer, link_id: via, reference: ref } });
    setReview(null); await refresh("/subscriptions", "/users/me");
  }, "Thanks. We'll check your payment and start the plan, usually within one working day");
  const schedule = () => run("pay", async () => { await api("/subscriptions/change", { body: { plan: review!.plan.code, organization_id: org } }); setReview(null); await refresh("/subscriptions"); }, "Plan change scheduled");
  const q = review?.quote, down = q?.kind === "downgrade", free = q?.amount_paise === 0;
  const dialogs = <>
    <Dialog open={!!review} onClose={() => setReview(null)} title={down ? `Move to ${review?.plan.name}?` : `${q?.kind === "renew" ? "Renew" : "Choose"} ${review?.plan.name}`}>{review && q && (down ? <><p className="mb-5 text-soft">You keep your current plan until it ends. After that, renew at {rupees(q.price_paise)}. Nothing to pay now.</p><Button busy={busy === "pay"} onClick={schedule}>Schedule the change</Button></> : <form onSubmit={(e) => { e.preventDefault(); pay(); }}>
      <dl className="mb-5 space-y-2 border-y border-rule py-4 tabular-nums">
        <div className="flex justify-between gap-4"><dt>{review.plan.name}, {review.plan.period_months === 12 ? "one year" : "one month"}</dt><dd>{review.plan.list_price_paise > q.price_paise && <s className="mr-2 text-soft"><span className="sr-only">Original price </span>{rupees(review.plan.list_price_paise)}</s>}{rupees(q.price_paise)}</dd></div>
        {q.credit_paise > 0 && <div className="flex justify-between gap-4"><dt>Unused part of your current plan</dt><dd>−{rupees(q.credit_paise)}</dd></div>}
        {q.coupon && <div className="flex justify-between gap-4 text-tick"><dt>{q.coupon.description} <span className="text-soft">({q.coupon.code})</span></dt><dd>−{rupees(q.discount_paise)}</dd></div>}
        <div className="flex justify-between text-xl font-bold"><dt>To pay now</dt><dd>{rupees(q.amount_paise)}</dd></div>
        {q.gst_percent > 0 && !free && <div className="flex justify-between text-soft"><dt>Includes GST at {q.gst_percent}%</dt><dd>{rupees(q.gst_paise)}</dd></div>}
      </dl>
      <div className="mb-5">{q.coupon ? <p className="flex flex-wrap items-center gap-x-3">Coupon <b>{q.coupon.code}</b> applied.<Button kind="quiet" size="sm" busy={busy === "coupon"} onClick={removeCode}>Remove</Button></p> :
        <div className="flex items-end gap-2"><Text label="Coupon code (optional)" wrap="flex-1" value={code} autoCapitalize="characters" maxLength={40} onChange={(e) => setCode(e.target.value)} error={codeError || null} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (code.trim()) apply(); } }} /><Button kind="plain" className={codeError ? "mb-7" : ""} busy={busy === "coupon"} disabled={!code.trim()} onClick={apply}>Apply</Button></div>}</div>
      {!free && <details className="mb-5" open={!!org}><summary className="font-semibold">Billing details for the invoice</summary><div className="mt-3 space-y-4">
        {org && <Text label="Name on the invoice" maxLength={160} value={buyer.name} onChange={(e) => setBuyer({ ...buyer, name: e.target.value })} hint="Your institution's registered name." />}
        {org && <Text label="GSTIN (optional)" maxLength={15} autoCapitalize="characters" value={buyer.gstin} onChange={(e) => setBuyer({ ...buyer, gstin: e.target.value.toUpperCase() })} hint="Add it to claim the GST back as input credit." />}
        {!buyer.gstin && <Pick label="State" value={buyer.state} onChange={(e) => setBuyer({ ...buyer, state: e.target.value })}><option value="">Choose your state</option>{STATES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</Pick>}
      </div></details>}
      <p className="mb-5 text-soft">{free ? "Your coupon covers the whole price, so there's nothing to pay." : "This is a single payment. We'll remind you before the plan ends, and nothing is charged by itself."} See the <Link href="/terms" target="_blank" className="text-pen underline underline-offset-4">terms</Link>.</p>
      {(free || q.online) && <Button type="submit" busy={busy === "pay"}>{free ? `Start ${review.plan.name}` : `Pay ${rupees(q.amount_paise)}`}</Button>}
      {!free && !q.online && !q.links.length && <Notice tone="warn">Online payment isn't available right now. Please try again later or contact support.</Notice>}
      {!free && q.links.length > 0 && <fieldset className="mt-6 border-t border-rule pt-5"><legend className="sr-only">Other ways to pay</legend>
        <p className="mb-3 font-semibold">{q.online ? "Or pay another way" : "How to pay"}</p>
        <div className="mb-4 grid gap-2">{q.links.map((l) => <label key={l.id} className={`flex cursor-pointer items-center gap-3 rounded-md border p-3 ${via === l.id ? "border-pen bg-pen-wash" : "border-edge"}`}><input type="radio" name="via" className="size-5 accent-pen" checked={via === l.id} onChange={() => { setVia(l.id); setRef(""); }} />{l.label}</label>)}</div>
        {(() => { const l = q.links.find((x) => x.id === via); if (!l) return null; const upi = upiId(l.url); return <div className="grid gap-4 rounded-md bg-desk p-4">
          <ol className="list-decimal space-y-1.5 pl-5"><li>Pay exactly <b>{rupees(q.amount_paise)}</b>. <a href={l.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-pen underline underline-offset-4">Open {l.label}</a>{upi && <span className="text-soft"> or, on a computer, pay to UPI ID <b className="code text-ink">{upi}</b> from your phone</span>}.</li>{l.instructions && <li>{l.instructions}</li>}<li>Enter the transaction reference from your bank or UPI app below.</li></ol>
          <Text label="Transaction reference" required minLength={4} maxLength={60} pattern="[A-Za-z0-9][A-Za-z0-9 ./_#\-]*" autoComplete="off" value={ref} onChange={(e) => setRef(e.target.value)} hint="Also called UTR, UPI reference or transaction ID." />
          <div><Button kind="main" busy={busy === "claim"} disabled={ref.trim().length < 4} onClick={claim}>I&apos;ve paid, send for approval</Button></div>
          <p className="text-sm text-soft">Your plan starts once our team confirms the payment arrived, usually within one working day. You&apos;ll get an email and the invoice.</p></div>; })()}
      </fieldset>}</form>)}</Dialog>
    <Dialog open={!!sandbox} onClose={() => setSandbox(null)} title="Test payment"><p className="mb-5 text-soft">No money moves here. This stands in for Razorpay while you develop, and sends the same signed message to the server.</p>{sandbox && <div className="flex flex-wrap gap-3">{[true, false].map((ok) => <Button key={String(ok)} kind={ok ? "main" : "plain"} disabled={waiting} onClick={async () => { const o = sandbox; await api("/dev/pay", { body: { payment_id: o.payment_id, succeed: ok } }).catch((e) => toast(e.message, true)); setSandbox(null); settle(o); }}>{ok ? "Payment succeeds" : "Payment fails"}</Button>)}</div>}</Dialog>
    {waiting && <div className="my-4"><Notice><span className="flex items-center gap-3"><Spinner />Confirming your payment. Keep this page open.</span></Notice></div>}
  </>;
  return { choose, dialogs, busy };
}
