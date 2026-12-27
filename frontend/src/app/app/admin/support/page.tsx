"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Messages, statusName, type Thread } from "@/components/tickets";
import { Button, Empty, Field, Load, Tabs, Tag, useAction } from "@/components/ui";
import { api, dateTime, refresh, useApi } from "@/lib/api";

type Inbox = { counts: Record<string, number>; tickets: { id: string; subject: string; category: string; status: Thread["status"]; updated_at: string; person: string; email: string }[] };

function Support() {
  const search = useSearchParams(), [status, setStatus] = useState<"open" | "answered" | "closed" | "all">("open"), list = useApi<Inbox>(`/admin/support?status=${status}`);
  const [id, setId] = useState<string | null>(search.get("ticket")), t = useApi<Thread>(id ? `/admin/support/${id}` : null), { busy, run } = useAction(), [reply, setReply] = useState("");
  useEffect(() => setReply(""), [id]);
  const send = (close: boolean) => run("reply", async () => { await api(`/admin/support/${id}/reply`, { body: { message: reply, close } }); setReply(""); await Promise.all([t.mutate(), list.mutate()]); refresh("/admin/support"); }, close ? "Reply sent and request closed" : "Reply sent");
  const c = list.data?.counts ?? {};
  return <><div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><h1>Support</h1><p className="mt-2 text-soft">Replies go to the person by email and in the app.</p></div><Tabs label="Show" value={status} onChange={setStatus} options={[["open", `Waiting (${c.open ?? 0})`], ["answered", `Answered (${c.answered ?? 0})`], ["closed", "Closed"], ["all", "All"]]} /></div>
    <div className="grid grid-cols-1 gap-x-10 gap-y-8 lg:grid-cols-[22rem_minmax(0,1fr)]">
      <Load of={list}>{list.data?.tickets.length ? <ul className="divide-y divide-rule border-y border-rule">{list.data.tickets.map((x) => <li key={x.id}><button type="button" aria-current={x.id === id ? "true" : undefined} onClick={() => setId(x.id)} className={`w-full px-2 py-3 text-left ${x.id === id ? "bg-pen-wash" : "hover:bg-desk"}`}><span className="block font-medium">{x.subject}</span><span className="text-base text-soft">{x.person}, {x.category.toLowerCase()}, {dateTime(x.updated_at)}</span></button></li>)}</ul> : <Empty title="Nothing here">New requests from learners appear here.</Empty>}</Load>
      <div className="min-w-0">{!id ? <p className="text-soft">Choose a request to read it.</p> : <Load of={t}>{t.data && <>
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3"><div><h2>{t.data.subject}</h2><p className="text-soft">{t.data.category_name}. {t.data.person ? <Link className="text-pen hover:underline" href={`/app/admin/people/${t.data.person.id}`}>{t.data.person.name}, {t.data.person.email}</Link> : "Deleted account"}</p></div><Tag tone={t.data.status === "open" ? "warn" : "plain"}>{statusName[t.data.status]}</Tag></div>
        <Messages t={t.data} staffName="Our team" personName={t.data.person?.name ?? "Learner"} />
        <form className="mt-6 space-y-3" onSubmit={(e) => { e.preventDefault(); send(false); }}><Field label="Reply">{(p) => <textarea {...p} required maxLength={5000} rows={5} className="field" value={reply} onChange={(e) => setReply(e.target.value)} />}</Field>
          <div className="flex flex-wrap gap-3"><Button type="submit" busy={busy === "reply"} disabled={!reply.trim()}>Send reply</Button><Button kind="plain" disabled={!reply.trim() || !!busy} onClick={() => send(true)}>Send and close</Button>{t.data.status !== "closed" && <Button kind="quiet" onClick={() => run("close", async () => { await api(`/admin/support/${id}/status`, { body: { status: "closed" } }); await Promise.all([t.mutate(), list.mutate()]); }, "Request closed")}>Close without replying</Button>}</div></form></>}</Load>}</div>
    </div></>;
}
export default function SupportPage() { return <Suspense><Support /></Suspense>; }
