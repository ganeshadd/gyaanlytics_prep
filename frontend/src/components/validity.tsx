"use client";
import Link from "next/link";
import { date, num, type Me, type Validity } from "@/lib/api";
import { Tag } from "./ui";

/** A short warning tag when a plan is ending soon or has ended. */
export function validityTag(v: Validity | null | undefined) {
  if (!v) return <Tag>No plan</Tag>;
  if (v.state === "grace") return <Tag tone="bad">Ended</Tag>;
  if (v.state === "renew_soon" || (v.state === "ending" && (v.days_left ?? 99) <= 7)) return <Tag tone="warn">{v.days_left === 1 ? "1 day left" : `${v.days_left} days left`}</Tag>;
  return null;
}

const days = (n: number | null) => (n === 1 ? "1 day" : `${n} days`);

/** One line about how long a plan lasts, worded the same everywhere. */
export function validityLine(v: Validity | null | undefined): { text: string; tone: "plain" | "warn" | "bad" } {
  if (!v) return { text: "No plan", tone: "plain" };
  switch (v.state) {
    case "free": return { text: "Free plan, no end date", tone: "plain" };
    case "grace": return { text: `Ended ${date(v.valid_until!)}. Renew by ${date(v.grace_until ?? v.valid_until!)} to keep access`, tone: "bad" };
    case "ending": return { text: `Ends ${date(v.valid_until!)}, in ${days(v.days_left)}`, tone: (v.days_left ?? 99) <= 7 ? "warn" : "plain" };
    case "renew_soon": return { text: `Ends ${date(v.valid_until!)}, in ${days(v.days_left)}`, tone: "warn" };
    default: return { text: `Valid till ${date(v.valid_until!)}`, tone: "plain" };
  }
}

const toneClass = { plain: "text-soft", warn: "text-warn font-semibold", bad: "text-wrong font-semibold" };

/** The sidebar's plan summary: credits, validity, and any college seat. */
export function PlanSummary({ u }: { u: Me }) {
  const line = validityLine(u.plan), seats = u.organizations.filter((o) => o.has_seat && o.plan);
  return <div className="text-base">
    <span className="flex justify-between gap-2"><span className="truncate font-medium">{u.plan?.name ?? "No plan"}</span><span className="shrink-0 tabular-nums">{num(u.credits.balance)} credits</span></span>
    <span className={`mt-0.5 block text-sm ${toneClass[line.tone]}`}>{line.text}</span>
    {seats.map((o) => { const l = validityLine(o.plan); return <span key={o.id} className={`mt-0.5 block text-sm ${toneClass[l.tone]}`}>Seat from {o.name}: {l.text.charAt(0).toLowerCase() + l.text.slice(1)}</span>; })}
  </div>;
}

/** A banner in the last week of a plan, and after it ends. Seat holders are told to ask their college, not to pay. */
export function RenewBanner({ u }: { u: Me }) {
  const items: { key: string; text: string; href?: string; tone: "warn" | "bad" }[] = [];
  const p = u.plan;
  if (p && (p.state === "renew_soon" || p.state === "grace" || (p.state === "ending" && (p.days_left ?? 99) <= 7))) {
    const l = validityLine(p);
    items.push({ key: "me", text: `${p.name}: ${l.text.charAt(0).toLowerCase() + l.text.slice(1)}.`, href: p.state === "ending" && p.source === "promotion" ? "/app/plans" : "/app/plans", tone: p.state === "grace" ? "bad" : "warn" });
  }
  for (const o of u.organizations) {
    const v = o.plan;
    if (!v || !(v.state === "renew_soon" || v.state === "grace" || (v.state === "ending" && (v.days_left ?? 99) <= 7))) continue;
    if (o.role !== "admin" && !o.has_seat) continue;
    const l = validityLine(v), what = `${o.name}'s plan: ${l.text.charAt(0).toLowerCase() + l.text.slice(1)}.`;
    items.push(o.role === "admin" ? { key: o.id, text: what, href: "/app/workspace", tone: v.state === "grace" ? "bad" : "warn" } : { key: o.id, text: `${what} Ask your ${o.kind === "trainer" ? "trainer" : "college"} to renew it.`, tone: v.state === "grace" ? "bad" : "warn" });
  }
  if (!items.length) return null;
  return <>{items.map((i) => <p key={i.key} role="status" className={`border-b border-rule px-4 py-1.5 text-center text-base ${i.tone === "bad" ? "bg-wrong-wash text-wrong" : "bg-warn-wash"}`}>{i.text}{i.href && <> <Link href={i.href} className="font-semibold underline underline-offset-4">Renew</Link></>}</p>)}</>;
}
