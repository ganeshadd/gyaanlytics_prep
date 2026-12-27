"use client";
import { Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { DocStatus } from "@/components/documents";
import { Button, Empty, Load, Text, useAction } from "@/components/ui";
import { api, bytes, useApi, type Doc } from "@/lib/api";

type K = { id: string; name: string; documents: Doc[] };
export default function Knowledge() {
  const k = useApi<K[]>("/admin/knowledge", { refreshInterval: (d?: K[]) => (d?.some((x) => x.documents.some((y) => ["queued", "processing"].includes(y.status))) ? 2000 : 0) }), { busy, run } = useAction(), [name, setName] = useState("");
  return <><h1>Knowledge</h1><p className="mt-2 mb-7 max-w-[65ch] text-soft">Files an assistant can draw on for everyone. Attach a knowledge base under Assistants. Learners see a file's name as a source, but not its text.</p>
    <form className="mb-9 flex flex-wrap items-end gap-3" onSubmit={async (e) => { e.preventDefault(); if (await run("new", async () => { await api("/admin/knowledge", { body: { name } }); await k.mutate(); }, "Knowledge base created")) setName(""); }}><Text label="New knowledge base" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} wrap="w-72" /><Button type="submit" kind="plain" busy={busy === "new"}>Create</Button></form>
    <Load of={k}>{!k.data?.length ? <Empty title="No knowledge bases yet">Create one for each assistant or course.</Empty> : <ul className="divide-y divide-rule border-y border-edge">{k.data.map((b) => <li key={b.id} className="py-6"><div className="flex items-center justify-between gap-4"><h2>{b.name}</h2><label className="inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-md border border-edge px-3 font-semibold hover:bg-desk has-focus-visible:outline-3 has-focus-visible:outline-pen"><Upload className="size-4" />Upload<input type="file" className="sr-only" accept=".pdf,.docx,.pptx,.xlsx,.txt,.md" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) run("up", async () => { const f = new FormData(); f.set("file", file); await api(`/admin/knowledge/${b.id}/documents`, { body: f }); await k.mutate(); }, "File uploaded"); }} /></label></div>
      {b.documents.length === 0 ? <p className="mt-2 text-soft">No files yet.</p> : <ul className="mt-3">{b.documents.map((d) => <li key={d.id} className="flex min-h-11 items-center gap-4"><span className="min-w-0 flex-1 truncate">{d.filename}{d.error && <span className="ml-2 text-wrong">{d.error}</span>}</span><DocStatus d={d} /><span className="text-soft tabular-nums">{bytes(d.size_bytes)}</span><Button kind="quiet" size="icon" aria-label={`Delete ${d.filename}`} onClick={() => confirm(`Delete ${d.filename} for good?`) && run(d.id, async () => { await api(`/admin/knowledge/documents/${d.id}`, { method: "DELETE" }); await k.mutate(); }, "File deleted")}><Trash2 /></Button></li>)}</ul>}</li>)}</ul>}</Load></>;
}
