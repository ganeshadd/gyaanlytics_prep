"use client";
import { FolderPlus, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, bytes, plural, refresh, useApi, type Doc } from "@/lib/api";
import { Button, Dialog, Empty, LinkButton, Load, Meter, Table, Tag, Text, useAction } from "./ui";

type Data = { documents: Doc[]; quota: { used: number; max: number; used_bytes: number; max_bytes: number }; max_upload_mb: number; collections: { id: string; name: string; organization_id: string | null }[] };
export const DocStatus = ({ d }: { d: Doc }) => d.status === "ready" ? <Tag tone="good">Ready</Tag> : d.status === "failed" ? <Tag tone="bad">Couldn't read</Tag> : <Tag>{d.status === "queued" ? "Waiting" : "Reading"}</Tag>;
const ACCEPT = ".pdf,.docx,.pptx,.xlsx,.txt,.md";

/** Personal documents, or a workspace's shared ones when `org` is set. */
export function Documents({ org }: { org?: string }) {
  const data = useApi<Data>("/documents", { refreshInterval: (d?: Data) => (d?.documents.some((x) => ["queued", "processing"].includes(x.status)) ? 2000 : 0) });
  const { busy, run } = useAction(), input = useRef<HTMLInputElement>(null);
  const [folder, setFolder] = useState(""), [over, setOver] = useState(false), [gone, setGone] = useState<Doc | null>(null), [naming, setNaming] = useState(false), [name, setName] = useState("");
  const d = data.data, mine = d?.documents.filter((x) => (org ? x.organization_id === org : !x.organization_id)) ?? [], folders = d?.collections.filter((x) => (org ? x.organization_id === org : !x.organization_id)) ?? [];
  const shown = folder ? mine.filter((x) => x.collection_id === folder) : mine, locked = !org && d?.quota.max === 0;
  async function upload(files: FileList | null) {
    for (const file of Array.from(files ?? [])) {
      const form = new FormData(); form.set("file", file); form.set("organization_id", org ?? ""); form.set("collection_id", folder);
      if (!(await run("upload", () => api("/documents/upload", { body: form })))) break;
      await data.mutate();
    }
    if (input.current) input.current.value = "";
  }
  return (
    <Load of={data}>
      {locked ? <Empty title="Document uploads come with a paid plan" action={<LinkButton href="/app/plans">See plans</LinkButton>}>Upload your notes or a report, ask questions, and see the page each answer came from.</Empty> : <>
        <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }} className={`flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed px-5 py-5 ${over ? "border-pen bg-pen-wash" : "border-edge"}`}>
          <div><p className="font-semibold">Drop files here, or choose them</p><p className="text-soft">PDF, Word, PowerPoint, Excel, TXT or Markdown, up to {d?.max_upload_mb} MB each</p></div>
          <input ref={input} type="file" multiple accept={ACCEPT} className="sr-only" tabIndex={-1} aria-label="Files to upload" onChange={(e) => upload(e.target.files)} />
          <Button busy={busy === "upload"} onClick={() => input.current?.click()}><Upload />Upload files</Button>
        </div>
        {!org && d && <div className="mt-4 max-w-sm text-base text-soft"><p className="mb-1">{d.quota.used} of {plural(d.quota.max, "document")}, {bytes(d.quota.used_bytes)} of {bytes(d.quota.max_bytes)}</p><Meter value={Math.max(0, d.quota.max - d.quota.used)} max={d.quota.max} label="Documents left" /></div>}
        <div className="mt-8 mb-3 flex flex-wrap items-center gap-2"><label className="flex items-center gap-2"><span className="font-semibold">Collection</span><select className="field min-h-10! w-auto!" value={folder} onChange={(e) => setFolder(e.target.value)}><option value="">All documents</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label><Button kind="quiet" size="sm" onClick={() => setNaming(true)}><FolderPlus />New collection</Button>
          {folder && <Button kind="quiet" size="sm" onClick={async () => { if (await run("f", () => api(`/collections/${folder}`, { method: "DELETE" }), "Collection removed. Its documents are still here")) { setFolder(""); data.mutate(); } }}><Trash2 />Remove collection</Button>}</div>
        {shown.length === 0 ? <Empty title={folder ? "This collection is empty" : "No documents yet"}>{folder ? "Upload a file here, or move one in from All documents." : "Start with lecture notes or a chapter you're revising."}</Empty> :
          <Table label="Documents" head={["Name", "Status", "Collection", "Size", ""]}>{shown.map((x) => <tr key={x.id}><td className="max-w-xs"><span className="block truncate font-medium" title={x.filename}>{x.filename}</span>{x.error && <span className="block text-base text-wrong">{x.error}</span>}</td><td><DocStatus d={x} /></td>
            <td><select aria-label={`Collection for ${x.filename}`} className="field min-h-9! w-40! py-1!" value={x.collection_id ?? ""} onChange={(e) => run("m", () => api(`/documents/${x.id}`, { method: "PATCH", body: { collection_id: e.target.value || null } })).then(() => data.mutate())}><option value="">None</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></td><td className="whitespace-nowrap tabular-nums">{bytes(x.size_bytes)}</td><td className="text-right"><Button kind="quiet" size="icon" aria-label={`Delete ${x.filename}`} onClick={() => setGone(x)}><Trash2 /></Button></td></tr>)}</Table>}
      </>}
      <Dialog open={!!gone} onClose={() => setGone(null)} title="Delete this document?"><p className="mb-5 text-soft"><b className="text-ink">{gone?.filename}</b> and everything we stored from it will be removed for good. Chats that used it stay, but can't look in it again.</p><div className="flex gap-3"><Button kind="danger" busy={busy === "del"} onClick={async () => { if (await run("del", () => api(`/documents/${gone!.id}`, { method: "DELETE" }), "Document deleted")) { setGone(null); data.mutate(); refresh("/conversations/"); } }}>Delete document</Button><Button kind="quiet" onClick={() => setGone(null)}>Keep it</Button></div></Dialog>
      <Dialog open={naming} onClose={() => setNaming(false)} title="New collection"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("c", async () => { const r = await api("/collections", { body: { name, organization_id: org ?? null } }); await data.mutate(); setFolder(r.id); }, "Collection created")) { setName(""); setNaming(false); } }}><Text label="Name" required maxLength={120} placeholder="Semester 5" value={name} onChange={(e) => setName(e.target.value)} /><Button type="submit" busy={busy === "c"}>Create collection</Button></form></Dialog>
    </Load>
  );
}
