"use client";
import { date, useApi, type Offer } from "@/lib/api";

/** Coupons an administrator chose to advertise. */
export function OfferBanner({ audience, onUse }: { audience: "b2c" | "b2b"; onUse?: (code: string) => void }) {
  const offers = useApi<Offer[]>("/subscriptions/offers"), shown = (offers.data ?? []).filter((o) => o.audience === "any" || o.audience === audience);
  if (!shown.length) return null;
  return <ul className="mb-6 space-y-2">{shown.map((o) => <li key={o.code} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-dashed border-tick bg-tick-wash px-4 py-3 text-tick">
    <span><b>{o.description}.</b> Use code <b className="tracking-wide">{o.code}</b> at checkout{o.ends_at ? `, until ${date(o.ends_at)}` : ""}.</span>
    {onUse && <button type="button" onClick={() => onUse(o.code)} className="font-semibold underline underline-offset-4">Use this code</button>}</li>)}</ul>;
}
