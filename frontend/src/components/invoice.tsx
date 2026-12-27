"use client";
import { Printer } from "lucide-react";
import { Button, Tag } from "./ui";
import { date, rupees } from "@/lib/api";

export type Invoice = { number: string; tax_invoice: boolean; status: string; paid_at: string; plan: string; amount_paise: number; list_amount_paise: number; credit_paise: number; discount_paise: number; coupon: string | null; gst_percent: number; before_gst_paise: number; gst_paise: number; cgst_paise: number; sgst_paise: number; igst_paise: number; payment_reference: string; customer: string; email: string; buyer_gstin: string | null; buyer_state: string; seller: { name: string; address: string; gstin: string; state_name: string; sac: string; support_email: string } };

const Row = ({ label, value, strong }: { label: string; value: string; strong?: boolean }) => <div className={`flex justify-between gap-6 ${strong ? "text-xl font-bold" : ""}`}><dt>{label}</dt><dd>{value}</dd></div>;

/** A tax invoice when the business has a GSTIN, otherwise a payment receipt. */
export function InvoiceView({ d }: { d: Invoice }) {
  const half = d.gst_percent / 2;
  return <article className="print-only">
    <div className="mb-8 flex items-start justify-between gap-6"><div><h1>{d.tax_invoice ? "Tax invoice" : "Payment receipt"}</h1><p className="mt-1 text-soft">Number {d.number}, {date(d.paid_at)} {d.status === "refunded" && <Tag>Refunded</Tag>}</p></div><Button kind="plain" className="print:hidden" onClick={() => window.print()}><Printer />Print or save</Button></div>
    <div className="mb-8 grid gap-6 sm:grid-cols-2"><div><h2 className="text-lg">From</h2><p>{d.seller.name}</p><p className="whitespace-pre-line text-soft">{d.seller.address}</p>{d.seller.state_name && <p className="text-soft">{d.seller.state_name}</p>}{d.seller.gstin && <p>GSTIN {d.seller.gstin}</p>}</div>
      <div><h2 className="text-lg">Billed to</h2><p>{d.customer}</p>{d.email && <p className="break-words text-soft">{d.email}</p>}{d.buyer_state && <p className="text-soft">Place of supply: {d.buyer_state}</p>}{d.buyer_gstin && <p>GSTIN {d.buyer_gstin}</p>}</div></div>
    <dl className="space-y-2 border-y border-edge py-5 tabular-nums">
      <Row label={`${d.plan} plan${d.seller.sac ? `, SAC ${d.seller.sac}` : ""}`} value={rupees(d.list_amount_paise)} />
      {d.credit_paise > 0 && <Row label="Unused part of the previous plan" value={`−${rupees(d.credit_paise)}`} />}
      {d.discount_paise > 0 && <Row label={`Discount${d.coupon ? ` (${d.coupon})` : ""}`} value={`−${rupees(d.discount_paise)}`} />}
      <Row label="Taxable value" value={rupees(d.before_gst_paise)} />
      {d.igst_paise > 0 ? <Row label={`IGST at ${d.gst_percent}%`} value={rupees(d.igst_paise)} /> : d.gst_paise > 0 && <><Row label={`CGST at ${half}%`} value={rupees(d.cgst_paise)} /><Row label={`SGST at ${half}%`} value={rupees(d.sgst_paise)} /></>}
      <Row label="Total paid" value={rupees(d.amount_paise)} strong />
    </dl>
    <p className="mt-5 text-base break-all text-soft">Payment reference {d.payment_reference}</p>{d.seller.support_email && <p className="text-base text-soft">Questions? Write to {d.seller.support_email}</p>}
  </article>;
}
