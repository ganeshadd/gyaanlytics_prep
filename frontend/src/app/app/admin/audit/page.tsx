"use client";
import { useDeferredValue, useState } from "react";
import { Empty, Load, Table } from "@/components/ui";
import { dateTime, useApi } from "@/lib/api";

export default function Audit() {
  const [q, setQ] = useState(""), find = useDeferredValue(q), a = useApi<{ id: string; actor: string; action: string; detail: Record<string, unknown>; ip: string; created_at: string }[]>(`/admin/audit?q=${encodeURIComponent(find)}`);
  const text = (d: Record<string, unknown>) => Object.entries(d).map(([k, v]) => `${k.replaceAll("_", " ")}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ");
  return <><h1 className="mb-2">Audit trail</h1><p className="mb-6 max-w-[65ch] text-soft">Every administrative change, and every time someone opens an assistant's instructions. Entries can't be edited or deleted in the app.</p><input type="search" aria-label="Filter by action or person" placeholder="Filter by action or person" className="field mb-6 max-w-sm" maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} />
    <Load of={a}>{a.data?.length ? <Table label="Audit trail" head={["When", "Who", "Action", "Details", "Address"]}>{a.data.map((x) => <tr key={x.id} className="align-top"><td className="whitespace-nowrap">{dateTime(x.created_at)}</td><td>{x.actor}</td><td className="code whitespace-nowrap">{x.action}</td><td className="max-w-md break-words text-soft">{text(x.detail)}</td><td className="code">{x.ip}</td></tr>)}</Table> : <Empty title="Nothing matches" />}</Load></>;
}
