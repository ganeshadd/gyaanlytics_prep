"use client";
import { Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { Empty, LinkButton, Load, Page } from "@/components/ui";
import { dateTime, useApi, type Cover } from "@/lib/api";

export default function Chats() {
  const [q, setQ] = useState(""), find = useDeferredValue(q);
  const list = useApi<{ id: string; title: string; updated_at: string; assistant: { name: string; cover: Cover } }[]>(`/conversations${find ? `?q=${encodeURIComponent(find)}` : ""}`);
  return <Page title="Your chats" action={<label className="relative block w-full sm:w-80"><span className="sr-only">Search your chats</span><Search aria-hidden className="absolute top-3 left-3 size-5 text-soft" /><input type="search" maxLength={100} className="field pl-10!" placeholder="Search titles and messages" value={q} onChange={(e) => setQ(e.target.value)} /></label>}>
    <Load of={list}>{list.data?.length ? <ul className="divide-y divide-rule border-y border-rule">{list.data.map((c) => <li key={c.id}><Link href={`/app/chat/${c.id}`} className="flex items-center gap-4 px-1 py-3.5 hover:bg-desk"><span aria-hidden className={`book-${c.assistant.cover} h-10 w-3 shrink-0 rounded-[2px]`} /><span className="min-w-0 flex-1"><span className="block truncate font-semibold">{c.title}</span><span className="text-base text-soft">{c.assistant.name}</span></span><time className="shrink-0 text-base text-soft" dateTime={c.updated_at}>{dateTime(c.updated_at)}</time></Link></li>)}</ul> :
      find ? <Empty title={`Nothing matches “${find}”`}>Try fewer words, or a word you remember typing.</Empty> : <Empty title="No chats yet" action={<LinkButton href="/app">Choose an assistant</LinkButton>}>Every conversation is saved here until you delete it.</Empty>}</Load></Page>;
}
