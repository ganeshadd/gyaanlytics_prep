"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Messages, statusName, type Thread } from "@/components/tickets";
import { Button, Dialog, Empty, Field, Load, Page, Pick, Tag, Text, useAction } from "@/components/ui";
import { api, dateTime, useApi } from "@/lib/api";

type List = { categories: Record<string, string>; support_email: string; tickets: { id: string; subject: string; status: Thread["status"]; updated_at: string }[] };
const FAQ: [string, string][] = [
  ["How do credits work?", "Each reply uses credits according to its length, shown beside the reply. Credits refill every month. Lessons and checks never use credits."],
  ["My plan ended. Are my chats gone?", "No. Your chats, documents and progress stay. Choose a plan again to carry on."],
  ["Where's my invoice?", "Open Plans, find the payment at the bottom, and choose Receipt. You can print it or save it as a PDF."],
  ["I didn't get the confirmation email.", "Look in spam first. If it isn't there, send a request below and we'll confirm your address for you."],
];

function Help() {
  const list = useApi<List>("/support/tickets"), search = useSearchParams(), { busy, run } = useAction();
  const [open, setOpen] = useState<Thread | null>(null), [writing, setWriting] = useState(false), [f, setF] = useState({ subject: "", category: "technical", message: "" }), [reply, setReply] = useState("");
  const show = (id: string) => run(id, async () => setOpen(await api<Thread>(`/support/tickets/${id}`)));
  useEffect(() => { const t = search.get("ticket"); if (t) show(t); }, []); // eslint-disable-line
  return <Page title="Help" lead="Answers to common questions, and a way to reach our team.">
    <section className="mb-12"><h2 className="mb-4">Common questions</h2><div className="divide-y divide-rule border-y border-rule">{FAQ.map(([q, a]) => <details key={q} className="py-3"><summary className="font-semibold">{q}</summary><p className="mt-2 max-w-[65ch] text-soft">{a}</p></details>)}</div></section>
    <section><div className="mb-4 flex flex-wrap items-center justify-between gap-4"><h2>Your requests</h2><Button onClick={() => setWriting(true)}>Ask for help</Button></div>
      <Load of={list}>{list.data?.tickets.length ? <ul className="divide-y divide-rule border-y border-rule">{list.data.tickets.map((t) => <li key={t.id}><button type="button" onClick={() => show(t.id)} className="flex w-full flex-wrap items-center justify-between gap-3 py-3 text-left hover:bg-desk"><span className="font-medium">{t.subject}</span><span className="flex items-center gap-3 text-base text-soft"><Tag tone={t.status === "answered" ? "good" : "plain"}>{statusName[t.status]}</Tag>{dateTime(t.updated_at)}</span></button></li>)}</ul> : <Empty title="No requests yet">We usually reply within one working day, by email and here.</Empty>}
        {list.data?.support_email && <p className="mt-4 text-soft">You can also write to {list.data.support_email}.</p>}</Load></section>
    <Dialog open={writing} onClose={() => setWriting(false)} title="Ask for help"><form className="space-y-4" onSubmit={async (e) => { e.preventDefault(); if (await run("new", async () => { const r = await api("/support/tickets", { body: f }); await list.mutate(); setWriting(false); setF({ subject: "", category: "technical", message: "" }); show(r.id); }, "Request sent. We'll reply by email")) return; }}>
      <Pick label="What's it about?" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(list.data?.categories ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Pick>
      <Text label="Subject" required minLength={3} maxLength={160} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
      <Field label="Tell us what happened" hint="Include what you expected and what you saw. Don't include passwords or card numbers.">{(p) => <textarea {...p} required minLength={5} maxLength={5000} rows={6} className="field" value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} />}</Field>
      <Button type="submit" busy={busy === "new"}>Send request</Button></form></Dialog>
    <Dialog open={!!open} onClose={() => setOpen(null)} title={open?.subject ?? ""} wide>{open && <><p className="mb-4 text-soft">{open.category_name}. {statusName[open.status]}.</p><Messages t={open} />
      <form className="mt-5 space-y-3" onSubmit={async (e) => { e.preventDefault(); if (await run("reply", async () => setOpen(await api<Thread>(`/support/tickets/${open.id}/reply`, { body: { message: reply } })), "Reply sent")) { setReply(""); list.mutate(); } }}><Field label={open.status === "closed" ? "Write again to reopen this request" : "Reply"}>{(p) => <textarea {...p} required maxLength={5000} rows={3} className="field" value={reply} onChange={(e) => setReply(e.target.value)} />}</Field><div className="flex gap-3"><Button type="submit" busy={busy === "reply"}>Send</Button>{open.status !== "closed" && <Button kind="quiet" onClick={() => run("close", async () => { setOpen(await api<Thread>(`/support/tickets/${open.id}/close`, { method: "POST" })); list.mutate(); }, "Request closed")}>My problem is solved</Button>}</div></form></>}</Dialog>
  </Page>;
}
export default function HelpPage() { return <Suspense><Help /></Suspense>; }
