"use client";
import { Markdown } from "@/components/markdown";
import { Button, Empty, Load, Tag, useAction } from "@/components/ui";
import { api, dateTime, refresh, useApi } from "@/lib/api";

export default function Reports() {
  const r = useApi<{ id: string; assistant: string; reason: string; excerpt: string; status: string; created_at: string }[]>("/admin/reports"), { busy, run } = useAction();
  return <><h1 className="mb-2">Reported replies</h1><p className="mb-7 text-soft">You see the reply and the reason, not the rest of the chat.</p><Load of={r}>{r.data?.length ? <ul className="divide-y divide-rule border-y border-edge">{r.data.map((x) => <li key={x.id} className="grid grid-cols-1 gap-x-10 gap-y-3 py-6 lg:grid-cols-[18rem_1fr]"><div><p className="text-lg font-semibold">{x.reason}</p><p className="mb-3 text-soft">{x.assistant}, {dateTime(x.created_at)}</p>{x.status === "open" ? <Button kind="plain" size="sm" busy={busy === x.id} onClick={() => run(x.id, async () => { await api(`/admin/reports/${x.id}/resolve`, { method: "POST" }); await r.mutate(); refresh("/admin/dashboard"); }, "Report closed")}>Close report</Button> : <Tag>Closed</Tag>}</div><div className="max-h-72 overflow-y-auto border-l border-margin pl-5" tabIndex={0} role="region" aria-label="Reported reply"><Markdown text={x.excerpt} /></div></li>)}</ul> : <Empty title="No reports">When a learner flags a reply, it appears here.</Empty>}</Load></>;
}
