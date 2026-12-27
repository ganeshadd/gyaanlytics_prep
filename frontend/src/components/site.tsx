"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { num, plural, rupees, useApi, useSite, type Plan } from "@/lib/api";
import { SAMPLES } from "@/lib/samples";
import { Book, Logo } from "./book";
import { Markdown } from "./markdown";
import { OfferBanner } from "./offers";
import { LinkButton, Load, Tabs } from "./ui";

export function SiteHeader() {
  return (
    <header className="mx-auto flex max-w-7xl items-center justify-between gap-x-3 px-4 py-4 sm:px-8">
      <Link href="/" aria-label="Gyaanlytics AI home" className="flex"><Logo /></Link>
      <nav className="flex items-center gap-1"><a href="/#plans" className="hidden rounded-md px-3 py-2 font-semibold hover:bg-desk sm:block">Plans</a><a href="/#institutions" className="hidden rounded-md px-3 py-2 font-semibold hover:bg-desk sm:block">For institutions</a>
        <LinkButton href="/login" kind="quiet" size="sm">Log in</LinkButton><LinkButton href="/register" size="sm" className="max-sm:hidden">Start free</LinkButton></nav>
    </header>
  );
}
function SiteName() {
  const site = useSite(), d = site.data;
  return <span>{d?.business_name ?? "Gyaanlytics AI"}{d?.support_email && <>, <a href={`mailto:${d.support_email}`} className="underline underline-offset-4">{d.support_email}</a></>}</span>;
}
function names(list: string[]) {
  return list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
}

/** Who runs the AI models. The wording follows Administration > AI models, so it stays true when providers change. */
export function AiPromise() {
  const d = useSite().data;
  if (!d) return null;
  const hosted = d.ai?.hosted ?? [];
  if (!hosted.length) return <div><dt className="text-lg font-semibold">No outside AI company reads the questions</dt><dd className="max-w-[60ch] text-soft">The models run on servers managed by {d.business_name || "Gyaanlytics AI"}.</dd></div>;
  return <div><dt className="text-lg font-semibold">Questions aren't used to train AI</dt><dd className="max-w-[60ch] text-soft">Answers come from open models run by {names(hosted.map((h) => h.name))}. {hosted.filter((h) => h.note).map((h) => `${h.name} ${h.note}.`).join(" ")} The app sends the question and the passages needed to answer it, not your account details.</dd></div>;
}

export function AiWhere() {
  const d = useSite().data;
  if (!d) return null;
  const hosted = d.ai?.hosted ?? [];
  if (!hosted.length) return <p>Language models run on servers managed by {d.business_name || "Gyaanlytics AI"}. Your questions aren't sent to an outside AI company. Razorpay handles payments, and we never see your card or bank details.</p>;
  return <p>Answers are written by open language models that {names(hosted.map((h) => h.name))} run{hosted.length === 1 ? "s" : ""} for us, so each question, the recent conversation and the document passages needed to answer it are sent to {hosted.length === 1 ? "that company" : "one of these companies"}. The app doesn't add your name, email or payment details. {hosted.filter((h) => h.note).map((h) => `${h.name} ${h.note}.`).join(" ")} These companies may process data outside your country. Razorpay handles payments, and we never see your card or bank details.</p>;
}

export function SiteFooter() {
  return <footer className="border-t border-rule"><div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-8 text-soft sm:px-8"><SiteName /><nav className="flex gap-6"><Link href="/privacy" className="hover:text-ink">Privacy</Link><Link href="/terms" className="hover:text-ink">Terms</Link></nav></div></footer>;
}

/** Pick a book off the shelf and it opens at a real question. */
export function Shelf() {
  const [slug, pick] = useState(SAMPLES[0].slug);
  const s = SAMPLES.find((x) => x.slug === slug)!;
  return (
    <div>
      <div role="group" aria-label="Choose a tutor to see a sample answer" className="mx-auto flex max-w-7xl snap-x scroll-px-4 items-end gap-3 overflow-x-auto px-4 pt-5 pb-5 sm:px-8 xl:justify-between xl:gap-0">
        {SAMPLES.map((b) => <button key={b.slug} type="button" aria-pressed={b.slug === slug} aria-label={b.name} onClick={() => pick(b.slug)} className={`w-32 shrink-0 snap-start transition-transform duration-200 sm:w-36 ${b.slug === slug ? "-translate-y-3" : "hover:-translate-y-1.5"}`}><Book {...b} /></button>)}
      </div>
      <div className="mx-auto max-w-5xl px-4 sm:px-8">
        <div key={slug} className="turn grid grid-cols-1 rounded-sm border border-edge bg-page md:grid-cols-[17rem_1fr]">
          <div className="border-b border-rule p-6 md:border-r md:border-b-0"><h2>{s.name}</h2><p className="mt-2 text-soft">{s.about}</p></div>
          <div className="relative py-6 pr-5 pl-10 sm:pl-14 md:min-h-[21rem]">
            <span aria-hidden className="absolute inset-y-0 left-5 w-px bg-margin sm:left-8" />
            <p className="mb-4 text-lg font-semibold">{s.ask}</p><Markdown text={s.reply} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function allowance(p: Plan): string[] {
  const list = [`${num(p.monthly_credits)} credits a month`, p.assistants.length === 8 ? "All 8 assistants" : plural(p.assistants.length, "assistant")];
  list.push(p.max_documents ? `${plural(p.max_documents, "document")}, ${num(p.storage_mb)} MB` : "No document uploads");
  return list;
}
export const period = (p: Plan) => (p.period_months === 12 ? "a year" : "a month");

/** The original price is struck through for the eye and spelled out for screen readers. College prices are for each learner. */
function Price({ p }: { p: Plan }) {
  const each = p.audience === "b2b" ? p.seats : 1, off = p.list_price_paise > p.price_paise ? Math.floor(100 - (100 * p.price_paise) / p.list_price_paise) : 0;
  return <p>{off > 0 && <span className="mr-2 text-lg text-soft tabular-nums"><span className="sr-only">Original price </span><s>{rupees(p.list_price_paise / each)}</s></span>}<span className="text-2xl font-bold tabular-nums">{off > 0 && <span className="sr-only">Now </span>}{rupees(p.price_paise / each)}</span>{p.price_paise > 0 && <span className="text-soft"> {each > 1 ? `a learner, ${period(p).slice(2)}ly` : period(p)}</span>}{off > 0 && <span className="block text-base font-semibold text-tick">{off}% off</span>}</p>;
}

/** Plans as a comparison table on wide screens and a list on phones. */
export function PlanTable({ plans, action }: { plans: Plan[]; action: (p: Plan) => ReactNode }) {
  return (
    <div className="divide-y divide-rule border-y border-edge">
      {plans.map((p) => (
        <div key={p.code} className="grid items-center gap-x-6 gap-y-3 py-5 md:grid-cols-[minmax(0,13rem)_minmax(0,12.5rem)_1fr_auto]">
          <div><h3>{p.name}</h3><p className="text-soft">{p.tagline}</p></div>
          <Price p={p} />
          <ul className="flex flex-wrap gap-x-6 gap-y-1">{(p.audience === "b2b" ? [`${rupees(p.price_paise)} ${period(p)} in total`, `${num(p.monthly_credits)} shared credits`, "Cohorts and progress reports"] : allowance(p)).map((x) => <li key={x}>{x}</li>)}</ul>
          <div className="md:min-w-40 md:text-right">{action(p)}</div>
        </div>
      ))}
    </div>
  );
}

/** Text an administrator writes in Settings. */
export function SiteText({ field, missing }: { field: "refund_policy" | "grievance_officer"; missing: string }) {
  const site = useSite();
  return <p className="whitespace-pre-line">{site.data ? site.data[field] || missing : ""}</p>;
}

export function GstNote() {
  const site = useSite();
  return <>All prices are in rupees{site.data && site.data.gst_percent > 0 ? ` and include ${site.data.gst_percent}% GST` : ""}.</>;
}

export function PublicPlans() {
  const plans = useApi<Plan[]>("/subscriptions/plans");
  const [who, setWho] = useState<"b2c" | "b2b">("b2c");
  return (
    <section id="plans" className="mx-auto max-w-7xl scroll-mt-6 px-4 py-20 sm:px-8">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-5"><div><h2 className="text-3xl">Plans</h2><p className="mt-2 max-w-[60ch] text-soft">Each answer uses credits, according to its length. You see the cost beside every reply, and credits refill monthly.{" "}<GstNote /></p></div>
        <Tabs label="Plans for" value={who} onChange={setWho} options={[["b2c", "For you"], ["b2b", "For institutions"]]} /></div>
      <OfferBanner audience={who} />
      <Load of={plans}><PlanTable plans={(plans.data ?? []).filter((p) => p.audience === who)} action={(p) => <LinkButton href="/register" kind={p.code === "pro" ? "main" : "plain"}>{p.price_paise ? `Choose ${p.name}` : "Start free"}</LinkButton>} /></Load>
    </section>
  );
}
