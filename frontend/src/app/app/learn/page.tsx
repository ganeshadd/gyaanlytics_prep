"use client";
import Link from "next/link";
import { LinkButton, Load, Notice, Page } from "@/components/ui";
import { useApi } from "@/lib/api";

type Data = { next: { subject: string; topic: string; title: string; subject_name: string; reason: string } | null; subjects: { slug: string; name: string; about: string; total: number; done: number }[] };
export default function Learn() {
  const p = useApi<Data>("/learning/paths");
  return (
    <Page title="Learn" lead="Short lessons, in order. Read one, try the task, then ask the tutor about anything that isn't clear.">
      <Load of={p}>
        {p.data?.next && <div className="mb-8"><Notice action={<LinkButton size="sm" href={`/app/learn/${p.data.next.subject}?topic=${p.data.next.topic}`}>Open the lesson</LinkButton>}><b>Next for you: {p.data.next.title}</b> in {p.data.next.subject_name}. {p.data.next.reason}</Notice></div>}
        <ul className="grid border-t border-edge md:grid-cols-2 md:gap-x-14">{p.data?.subjects.map((s) => <li key={s.slug} className="border-b border-rule"><Link href={`/app/learn/${s.slug}`} className="group flex items-center justify-between gap-5 py-5"><span><span className="text-xl font-semibold group-hover:underline" style={{ fontStretch: "110%" }}>{s.name}</span><span className="block text-soft">{s.about}</span></span>
          <span className="shrink-0 text-right"><span className="flex gap-1" aria-hidden>{Array.from({ length: s.total }, (_, i) => <span key={i} className={`h-6 w-2 rounded-[1px] ${i < s.done ? "bg-tick" : "bg-rule"}`} />)}</span><span className="text-[0.9375rem] text-soft">{s.done} of {s.total}<span className="sr-only"> topics done</span></span></span></Link></li>)}</ul>
      </Load>
    </Page>
  );
}
