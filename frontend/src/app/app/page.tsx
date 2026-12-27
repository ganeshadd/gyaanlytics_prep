"use client";
import { Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Book } from "@/components/book";
import { Button, Dialog, Empty, LinkButton, Load, Notice, useAction } from "@/components/ui";
import { api, useApi, useMe, type Assistant, type Plan } from "@/lib/api";

export default function Shelf() {
  const router = useRouter(), me = useMe(), list = useApi<Assistant[]>("/assistants"), plans = useApi<Plan[]>("/subscriptions/plans");
  const paths = useApi<{ next: { subject: string; topic: string; title: string; subject_name: string; reason: string } | null }>("/learning/paths");
  const [q, setQ] = useState(""), [open, setOpen] = useState<Assistant | null>(null);
  const { busy, run } = useAction();
  const start = (a: Assistant, text?: string) => run(text ?? "start", async () => {
    const c = await api("/conversations", { body: { assistant_id: a.id } });
    if (text) sessionStorage.setItem(`draft:${c.id}`, text);
    router.push(`/app/chat/${c.id}`);
  });
  const needs = (a: Assistant) => plans.data?.find((p) => p.audience === "b2c" && p.tier >= a.min_tier && p.price_paise > 0)?.name;
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (list.data ?? []).filter((a) => words.every((w) => `${a.name} ${a.subject} ${a.description} ${a.audience}`.toLowerCase().includes(w))).sort((a, b) => Number(b.allowed) - Number(a.allowed));
  const next = paths.data?.next;

  return (
    <div className="mx-auto max-w-6xl px-4 py-7 sm:px-8 sm:py-10">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4"><h1>What are you working on{me.data ? `, ${me.data.name.split(" ")[0]}` : ""}?</h1>
        <label className="relative block w-full sm:w-72"><span className="sr-only">Find an assistant</span><Search aria-hidden className="absolute top-3 left-3 size-5 text-soft" /><input type="search" className="field pl-10!" placeholder="Find an assistant" value={q} onChange={(e) => setQ(e.target.value)} /></label></header>
      {next && !q && <div className="mb-9"><Notice action={<LinkButton size="sm" href={`/app/learn/${next.subject}?topic=${next.topic}`}>Open the lesson</LinkButton>}><b>Next for you: {next.title}</b> in {next.subject_name}. {next.reason}</Notice></div>}
      <Load of={list}>
        {shown.length === 0 ? <Empty title={`No assistant matches “${q}”`}>Try a subject, such as SQL or interviews.</Empty> :
          <ul className="grid grid-cols-2 gap-x-5 gap-y-9 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-8">
            {shown.map((a) => <li key={a.id}><button type="button" onClick={() => setOpen(a)} className="group block w-full text-left">
              <div className={`transition-transform duration-200 group-hover:-translate-y-1.5 ${a.allowed && a.available ? "" : "opacity-60 saturate-[0.35]"}`}><Book cover={a.cover} name={a.name} subject={a.subject} locked={!a.available ? "Switched off" : undefined} /></div>
              <p className="mt-3 text-base leading-snug text-soft">{!a.available ? "Not available right now" : a.allowed ? a.description : `Comes with ${needs(a) ?? "a bigger plan"}`}</p></button></li>)}
          </ul>}
      </Load>
      <Dialog open={!!open} onClose={() => setOpen(null)} title={open?.name ?? ""} wide>
        {open && <div className="grid gap-7 sm:grid-cols-[11rem_1fr]">
          <div className="max-sm:hidden"><Book cover={open.cover} name={open.name} subject={open.subject} /></div>
          <div><p>{open.description}</p>{open.audience && <p className="mt-1 text-soft">For {open.audience[0].toLowerCase() + open.audience.slice(1)}.</p>}
            <ul className="mt-4 list-disc space-y-1 pl-5 marker:text-margin">{open.features.map((f) => <li key={f}>{f}</li>)}</ul>
            {open.from_workspace && <p className="mt-4 text-soft">Your workspace pays for this assistant.</p>}
            {!open.available ? <div className="mt-6"><Notice tone="warn">This assistant is switched off at the moment. Try again later.</Notice></div> : open.allowed ? <>
              <Button className="mt-6" busy={busy === "start"} disabled={!!busy} onClick={() => start(open)}>Start a chat</Button>
              {open.starters.length > 0 && <div className="mt-6"><p className="mb-1 font-semibold">Or start with one of these</p><ul className="divide-y divide-rule border-y border-rule">{open.starters.map((s) => <li key={s}><button type="button" disabled={!!busy} onClick={() => start(open, s)} className="w-full py-2.5 text-left text-pen hover:underline">{s}</button></li>)}</ul></div>}
            </> : <div className="mt-6 flex flex-wrap items-center gap-4"><LinkButton href="/app/plans">See plans</LinkButton><span className="text-soft">Comes with {needs(open) ?? "a bigger plan"}.</span></div>}
          </div></div>}
      </Dialog>
    </div>
  );
}
