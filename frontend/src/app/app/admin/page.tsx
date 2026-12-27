"use client";
import { CircleAlert, CircleCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { DayBars, fillDays, Load, RankBars, Tabs } from "@/components/ui";
import { num, rupees, seconds, useApi } from "@/lib/api";

type Row = { name: string; replies: number; credits: number };
type D = { users: number; new_users: number; paying: number; paying_organizations: number; expiring: number; organizations: number; mrr_paise: number; requests: number; failed: number; first_token_p50_ms: number | null; duration_p95_ms: number | null; queue_p95_ms: number | null; open_reports: number; daily: { day: string; replies: number; people: number }[]; assistants: Row[]; by_organization: Row[]; plans: Row[]; models: Row[] };
type H = { engine: string; queue: { running: number; waiting: number; capacity: number }; models: Record<string, boolean>; search: boolean; worker: boolean; gpu: { utilization?: string; memory_used?: string; memory_total?: string } | null };
const Fact = ({ label, value, note }: { label: string; value: string; note?: React.ReactNode }) => <div><dt className="text-soft">{label}</dt><dd><span className="text-3xl font-bold tabular-nums">{value}</span>{note && <span className="block text-base text-soft">{note}</span>}</dd></div>;
const Light = ({ ok, children }: { ok: boolean; children: React.ReactNode }) => <li className="flex min-h-9 items-center gap-2.5">{ok ? <CircleCheck className="size-5 shrink-0 text-tick" aria-label="Working" /> : <CircleAlert className="size-5 shrink-0 text-wrong" aria-label="Problem" />}{children}</li>;

export default function Overview() {
  const [days, setDays] = useState<"7" | "30" | "90">("30"), d = useApi<D>(`/admin/dashboard?days=${days}`), h = useApi<H>("/admin/health", { refreshInterval: 10000 }), x = d.data, s = h.data;
  const [by, setBy] = useState<"assistants" | "plans" | "by_organization" | "models">("assistants");
  return <>
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4"><h1>Overview</h1><Tabs label="Period" value={days} onChange={setDays} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"]]} /></div>
    <Load of={d}>{x && <div className="grid grid-cols-1 gap-x-14 gap-y-12 xl:grid-cols-[minmax(0,1fr)_19rem]">
      <div className="min-w-0"><dl className="mb-12 grid grid-cols-2 gap-x-8 gap-y-7 md:grid-cols-4">
        <Fact label="Monthly revenue" value={rupees(Math.round(x.mrr_paise / 100) * 100)} note="After discounts, including GST" /><Fact label="Paying subscribers" value={num(x.paying)} note="Target is 5,000 by year end" /><Fact label="Paying workspaces" value={num(x.paying_organizations)} note={`of ${num(x.organizations)} created`} /><Fact label="People" value={num(x.users)} note={`${num(x.new_users)} new`} />
        <Fact label="Plans ending this week" value={num(x.expiring)} /><Fact label="Replies that worked" value={x.requests ? `${((100 * (x.requests - x.failed)) / x.requests).toFixed(1)}%` : "No data"} note={`${num(x.failed)} of ${num(x.requests)} failed`} /><Fact label="Typical wait for first word" value={x.first_token_p50_ms != null ? seconds(x.first_token_p50_ms) : "No data"} note="Half of replies are faster" /><Fact label="Slowest replies" value={x.duration_p95_ms != null ? seconds(x.duration_p95_ms) : "No data"} note={x.queue_p95_ms != null ? `95% are faster. Queue ${seconds(x.queue_p95_ms)}` : undefined} /></dl>
        <section className="mb-12"><h2 className="mb-3">Replies each day</h2><DayBars name="replies" data={fillDays(x.daily.map((r) => ({ day: r.day, value: r.replies })), Number(days))} /></section>
        <section><div className="mb-6 flex flex-wrap items-center justify-between gap-4"><h2>Replies by</h2><Tabs label="Group replies by" value={by} onChange={setBy} options={[["assistants", "Assistant"], ["plans", "Plan"], ["by_organization", "Workspace"], ["models", "Model"]]} /></div><RankBars unit="replies" rows={x[by].map((r) => ({ name: r.name, value: r.replies }))} /></section></div>
      <aside className="space-y-8"><section className="rounded-lg bg-desk p-5"><h2 className="mb-3">Right now</h2><Load of={h}>{s && <ul>
        <Light ok={s.engine !== "demo"}>{s.engine === "demo" ? "Demo replies, no model" : s.engine === "hosted" ? "Hosted models" : "Ollama connected"}</Light>{s.engine !== "demo" && Object.entries(s.models).map(([m, ok]) => <Light key={m} ok={ok}>{m}{!ok && ": not responding"}</Light>)}<Light ok={s.search}>Document search</Light><Light ok={s.worker}>Background worker</Light>
        <li className="mt-3 border-t border-rule pt-3">{s.queue.running} of {s.queue.capacity} replies running, {s.queue.waiting} waiting</li><li className="text-soft">{s.gpu ? `GPU ${s.gpu.utilization}% busy, ${s.gpu.memory_used} of ${s.gpu.memory_total} MB` : "No GPU readings yet."}</li></ul>}</Load></section>
        {x.open_reports > 0 && <p><Link href="/app/admin/reports" className="font-semibold text-pen underline underline-offset-4">{x.open_reports} reported {x.open_reports === 1 ? "reply needs" : "replies need"} a look</Link></p>}</aside>
    </div>}</Load></>;
}
