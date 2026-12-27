"use client";
import { ArrowUp, Copy, Check, Flag, Paperclip, RotateCcw, Square, ThumbsDown, ThumbsUp, Trash2, Pencil } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Markdown, useCopy } from "@/components/markdown";
import { Button, Dialog, LinkButton, Load, Notice, Text, useAction, useToast } from "@/components/ui";
import { api, ApiError, plural, refresh, seconds, streamChat, useApi, type Assistant, type Doc, type Message, type Source } from "@/lib/api";

type Chat = { id: string; title: string; assistant: Assistant; documents: { id: string; filename: string; status: string }[]; messages: Message[] };

/** The margin of the page: what a reply cost, how long it took and where it came from. */
function Row({ margin, children }: { margin?: React.ReactNode; children: React.ReactNode }) {
  return <div className="grid grid-cols-1 md:grid-cols-[7.5rem_minmax(0,1fr)]"><div className="pr-4 text-[0.9375rem] leading-snug text-soft md:pt-1 md:text-right">{margin}</div><div className="min-w-0 max-md:pl-0 md:pl-7">{children}</div></div>;
}

export default function ChatPage() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), toast = useToast();
  const chat = useApi<Chat>(`/conversations/${id}`);
  const [draft, setDraft] = useState(""), [asked, setAsked] = useState<string | null>(null), [live, setLive] = useState(""), [sources, setSources] = useState<Source[]>([]);
  const [phase, setPhase] = useState<"idle" | "waiting" | "writing">("idle"), [place, setPlace] = useState(0), [redo, setRedo] = useState(false), [error, setError] = useState<ApiError | null>(null);
  const [panel, setPanel] = useState<"docs" | "rename" | "delete" | null>(null), [report, setReport] = useState<Message | null>(null), [shown, setShown] = useState<Source | null>(null);
  const stop = useRef<AbortController | null>(null), end = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null), stick = useRef(true);
  const busy = phase !== "idle";

  const send = useCallback(async (text: string | null) => {
    const question = text?.trim();
    if (text !== null && !question) return;
    const abort = new AbortController();
    stop.current = abort; stick.current = true;
    setError(null); setLive(""); setSources([]); setPlace(0); setPhase("waiting"); setRedo(text === null);
    if (question) { setAsked(question); setDraft(""); }
    let failed: ApiError | null = null, pending = "", frame = 0;
    const paint = () => { frame = 0; setLive(pending); };
    try {
      await streamChat(text === null ? { conversation_id: id, regenerate: true } : { conversation_id: id, message: question }, {
        queue: (d) => setPlace(d.place), start: (d) => { setPlace(0); setSources(d.sources); },
        delta: (d) => { pending += d.text; setPhase("writing"); if (!frame) frame = requestAnimationFrame(paint); },
        replace: (d) => { pending = d.text; setLive(pending); }, error: (d) => { failed = new ApiError(500, d.code, d.message); },
      }, abort.signal);
    } catch (e) {
      if (abort.signal.aborted) await new Promise((r) => setTimeout(r, 700)); // the server saves what was written
      else failed = e instanceof ApiError ? e : new ApiError(0, "offline", "The connection dropped. Check it and send your message again.");
    }
    cancelAnimationFrame(frame);
    await chat.mutate();
    setAsked(null); setLive(""); setPhase("idle"); setRedo(false); stop.current = null;
    if (failed) { setError(failed); if (question) setDraft(question); }
    refresh("/conversations", "/users/me", "/usage");
  }, [id]); // eslint-disable-line

  const first = useRef(false);
  useEffect(() => {
    if (!chat.data || first.current) return;
    first.current = true;
    const waiting = sessionStorage.getItem(`draft:${id}`);
    if (waiting) { sessionStorage.removeItem(`draft:${id}`); send(waiting); } else if (matchMedia("(pointer: fine)").matches) box.current?.focus();
  }, [chat.data, id, send]);
  useEffect(() => () => stop.current?.abort(), []);
  useEffect(() => { if (stick.current) end.current?.scrollIntoView({ block: "end" }); }, [chat.data?.messages.length, live, asked, phase]);
  useEffect(() => { const t = box.current; if (t) { t.style.height = "auto"; t.style.height = `${Math.min(t.scrollHeight, 220)}px`; } }, [draft]);

  if (!chat.data) return <div className="mx-auto max-w-4xl px-6 py-10"><Load of={chat}>{null}</Load></div>;
  const c = chat.data, a = c.assistant, messages = redo ? c.messages.slice(0, -1) : c.messages, empty = !messages.length && !asked;
  const vote = async (m: Message, value: "up" | "down") => { const v = m.feedback === value ? null : value; await chat.mutate({ ...c, messages: c.messages.map((x) => (x.id === m.id ? { ...x, feedback: v } : x)) }, false); api(`/messages/${m.id}/feedback`, { body: { value: v } }).catch((e) => toast(e.message, true)); };

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-rule px-4 py-2.5 sm:px-6">
        <div className="flex min-w-0 items-center gap-3"><span aria-hidden className={`book-${a.cover} h-9 w-3 shrink-0 rounded-[2px]`} /><div className="min-w-0"><h1 className="truncate text-lg leading-tight">{c.title}</h1><p className="truncate text-base leading-tight text-soft">{a.name}</p></div></div>
        <div className="flex shrink-0"><Button kind="quiet" size="icon" aria-label="Rename chat" onClick={() => setPanel("rename")}><Pencil /></Button><Button kind="quiet" size="icon" aria-label="Delete chat" onClick={() => setPanel("delete")}><Trash2 /></Button></div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={(e) => { const t = e.currentTarget; stick.current = t.scrollHeight - t.scrollTop - t.clientHeight < 80; }}>
        <div className="relative mx-auto min-h-full max-w-5xl px-4 py-7 sm:px-6">
          <span aria-hidden className="absolute inset-y-0 left-[8.9rem] hidden w-px bg-margin md:block" />
          {empty && <Row><h2 className="text-2xl">{a.description}</h2><p className="mt-5 mb-1 font-semibold">Try one of these</p><ul className="max-w-2xl divide-y divide-rule border-y border-rule">{a.starters.map((s) => <li key={s}><button type="button" disabled={!a.allowed} onClick={() => send(s)} className="w-full py-3 text-left text-pen hover:underline disabled:no-underline">{s}</button></li>)}</ul></Row>}
          <div className="space-y-7">
            {messages.map((m, i) => m.role === "user" ? <Row key={m.id} margin={<b className="text-ink">You</b>}><p className="max-w-[68ch] font-semibold whitespace-pre-wrap [overflow-wrap:anywhere]">{m.content}</p></Row> :
              <Row key={m.id} margin={<span className="flex gap-x-3 max-md:mb-1 md:flex-col"><span>{plural(m.credits, "credit")}</span><span>{seconds(m.duration_ms)}</span>{m.status === "stopped" && <span className="text-warn">Stopped early</span>}</span>}>
                <Markdown text={m.content} /><Sources list={m.sources} text={m.content} open={setShown} />
                <Tools m={m} last={i === messages.length - 1} busy={busy || !a.allowed} vote={vote} again={() => send(null)} report={() => setReport(m)} />
              </Row>)}
            {asked && <Row margin={<b className="text-ink">You</b>}><p className="max-w-[68ch] font-semibold whitespace-pre-wrap [overflow-wrap:anywhere]">{asked}</p></Row>}
            {busy && <Row margin={phase === "writing" ? "Writing" : undefined}><div aria-live="polite" aria-busy={phase === "writing"}>{live ? <Markdown text={live} writing /> : <p className="caret text-soft">{place > 0 ? `You're number ${place} in the queue` : "Thinking"}</p>}</div>{live && <Sources list={sources} text={live} open={setShown} />}</Row>}
          </div>
          <div ref={end} className="h-2" />
        </div>
      </div>

      <div className="border-t border-rule px-4 py-3 sm:px-6">
        <div className="mx-auto max-w-5xl md:pl-[9.3rem]">
          {error && <div className="mb-3"><Notice tone="bad" action={["credits_used", "credits_low", "plan_required"].includes(error.code) ? <LinkButton href="/app/plans" size="sm">See plans</LinkButton> : undefined}>{error.message}</Notice></div>}
          {!a.allowed ? <Notice tone="warn" action={<LinkButton href="/app/plans" size="sm">See plans</LinkButton>}>Your current plan doesn't include {a.name}. You can still read this chat.</Notice> : <>
            {c.documents.length > 0 && <p className="mb-2 flex flex-wrap items-center gap-x-2 text-base text-soft">Answering from {c.documents.map((d) => d.filename).join(", ")}</p>}
            <form onSubmit={(e) => { e.preventDefault(); if (!busy) send(draft); }} className="flex items-end gap-2 rounded-lg border border-edge p-1.5 focus-within:border-pen focus-within:ring-1 focus-within:ring-pen">
              <Button kind="quiet" size="icon" aria-label="Choose documents to answer from" onClick={() => setPanel("docs")}><Paperclip /></Button>
              <textarea ref={box} rows={1} aria-label={`Message ${a.name}`} placeholder={`Ask the ${a.name}`} value={draft} maxLength={12000} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && matchMedia("(pointer: fine)").matches) { e.preventDefault(); if (!busy) send(draft); } }} className="max-h-55 min-w-0 flex-1 resize-none bg-transparent py-2 outline-none" />
              {busy ? <Button size="icon" aria-label="Stop writing" onClick={() => stop.current?.abort()}><Square fill="currentColor" /></Button> : <Button type="submit" size="icon" aria-label="Send" disabled={!draft.trim()}><ArrowUp /></Button>}
            </form>
            <p className="mt-1.5 text-[0.9375rem] text-soft">AI can make mistakes. Check anything important.</p></>}
        </div>
      </div>

      <DocPicker open={panel === "docs"} close={() => setPanel(null)} chat={c} saved={() => chat.mutate()} />
      <Rename open={panel === "rename"} close={() => setPanel(null)} chat={c} saved={() => { chat.mutate(); refresh("/conversations"); }} />
      <Delete open={panel === "delete"} close={() => setPanel(null)} id={id} gone={() => { router.push("/app"); refresh("/conversations"); }} />
      <Report message={report} close={() => setReport(null)} />
      <Dialog open={!!shown} onClose={() => setShown(null)} title={shown?.document ?? ""}>{shown && <><p className="mb-3 text-soft">{shown.location || "From this file"}</p><blockquote className="border-l-2 border-margin pl-4 whitespace-pre-wrap">{shown.excerpt || "This passage comes from the assistant's own library, so its text isn't shown."}</blockquote></>}</Dialog>
    </div>
  );
}

function Sources({ list, text, open }: { list: Source[]; text: string; open: (s: Source) => void }) {
  if (!list?.length) return null;
  const used = list.filter((s) => text.includes(`[${s.n}]`)), rows = used.length ? used : list;
  return <div className="mt-4 text-base"><p className="font-semibold">{used.length ? "Sources" : "Passages the assistant was given"}</p><ul>{rows.map((s) => <li key={s.n}><button type="button" onClick={() => open(s)} className="min-h-8 text-left text-pen hover:underline">[{s.n}] {s.document}{s.location && `, ${s.location}`}</button></li>)}</ul></div>;
}

function Tools({ m, last, busy, vote, again, report }: { m: Message; last: boolean; busy: boolean; vote: (m: Message, v: "up" | "down") => void; again: () => void; report: () => void }) {
  const { copied, copy } = useCopy();
  return <div className="mt-2 -ml-2.5 flex text-soft">
    <Button kind="quiet" size="icon" aria-label={copied ? "Copied" : "Copy reply"} title="Copy" onClick={() => copy(m.content)} className="text-soft">{copied ? <Check /> : <Copy />}</Button>
    {last && <Button kind="quiet" size="icon" aria-label="Write this reply again" title="Write again" disabled={busy} onClick={again} className="text-soft"><RotateCcw /></Button>}
    <Button kind="quiet" size="icon" aria-label="Helpful" title="Helpful" aria-pressed={m.feedback === "up"} onClick={() => vote(m, "up")} className={m.feedback === "up" ? "text-tick" : "text-soft"}><ThumbsUp fill={m.feedback === "up" ? "currentColor" : "none"} /></Button>
    <Button kind="quiet" size="icon" aria-label="Not helpful" title="Not helpful" aria-pressed={m.feedback === "down"} onClick={() => vote(m, "down")} className={m.feedback === "down" ? "text-wrong" : "text-soft"}><ThumbsDown fill={m.feedback === "down" ? "currentColor" : "none"} /></Button>
    <Button kind="quiet" size="icon" aria-label="Report this reply" title="Report" onClick={report} className="text-soft"><Flag /></Button>
  </div>;
}

function DocPicker({ open, close, chat, saved }: { open: boolean; close: () => void; chat: Chat; saved: () => void }) {
  const docs = useApi<{ documents: Doc[] }>(open ? "/documents" : null), { busy, run } = useAction();
  const [ids, setIds] = useState<string[]>([]);
  useEffect(() => { if (open) setIds(chat.documents.map((d) => d.id)); }, [open]); // eslint-disable-line
  const ready = docs.data?.documents.filter((d) => d.status === "ready") ?? [];
  return <Dialog open={open} onClose={close} title="Answer from documents"><Load of={docs}>
    {ready.length === 0 ? <><p className="mb-5 text-soft">You have no documents ready yet. Upload your notes, slides or a report, then ask about them here.</p><LinkButton href="/app/documents">Go to documents</LinkButton></> : <>
      <p className="mb-3 text-soft">Replies in this chat will look in the files you choose and show where each answer came from.</p>
      <ul className="max-h-72 divide-y divide-rule overflow-y-auto border-y border-rule">{ready.map((d) => <li key={d.id}><label className="flex min-h-12 items-center gap-3 py-1"><input type="checkbox" className="size-5 accent-pen" checked={ids.includes(d.id)} onChange={(e) => setIds(e.target.checked ? [...ids, d.id] : ids.filter((x) => x !== d.id))} disabled={!ids.includes(d.id) && ids.length >= 20} /><span className="min-w-0 truncate">{d.filename}</span>{d.organization_id && <span className="ml-auto shrink-0 text-base text-soft">Workspace</span>}</label></li>)}</ul>
      <Button className="mt-5" busy={busy === "save"} onClick={async () => { if (await run("save", () => api(`/conversations/${chat.id}`, { method: "PATCH", body: { document_ids: ids } }))) { saved(); close(); } }}>{ids.length ? `Use ${plural(ids.length, "document")}` : "Use no documents"}</Button></>}
  </Load></Dialog>;
}
function Rename({ open, close, chat, saved }: { open: boolean; close: () => void; chat: Chat; saved: () => void }) {
  const [title, set] = useState(chat.title), { busy, run } = useAction();
  useEffect(() => { if (open) set(chat.title); }, [open, chat.title]);
  return <Dialog open={open} onClose={close} title="Rename chat"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("r", () => api(`/conversations/${chat.id}`, { method: "PATCH", body: { title } }), "Chat renamed")) { saved(); close(); } }}><Text label="Name" required maxLength={160} value={title} onChange={(e) => set(e.target.value)} /><Button type="submit" busy={!!busy}>Rename</Button></form></Dialog>;
}
function Delete({ open, close, id, gone }: { open: boolean; close: () => void; id: string; gone: () => void }) {
  const { busy, run } = useAction();
  return <Dialog open={open} onClose={close} title="Delete this chat?"><p className="mb-5 text-soft">It will be removed for good. This can't be undone.</p><div className="flex gap-3"><Button kind="danger" busy={!!busy} onClick={async () => { if (await run("d", () => api(`/conversations/${id}`, { method: "DELETE" }), "Chat deleted")) gone(); }}>Delete chat</Button><Button kind="quiet" onClick={close}>Keep it</Button></div></Dialog>;
}
function Report({ message, close }: { message: Message | null; close: () => void }) {
  const [reason, set] = useState(""), { busy, run } = useAction();
  return <Dialog open={!!message} onClose={close} title="Report this reply"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("r", () => api(`/messages/${message!.id}/report`, { body: { reason } }), "Report sent")) { set(""); close(); } }}><p className="text-soft">Our team will see this reply and your reason, but not the rest of the chat.</p><div><label htmlFor="why" className="mb-1 block font-semibold">What's wrong with it?</label><textarea id="why" required minLength={3} maxLength={500} rows={4} className="field" value={reason} onChange={(e) => set(e.target.value)} /></div><Button type="submit" busy={!!busy}>Send report</Button></form></Dialog>;
}
