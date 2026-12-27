"use client";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { validityTag } from "@/components/validity";
import { Empty, Load, Table } from "@/components/ui";
import { date, num, useApi, type Validity } from "@/lib/api";

type W = { id: string; name: string; kind: string; members: number; seats_used: number; plan: ({ name: string; seats: number; status: string } & Validity) | null; credits: number; created_at: string };

export default function Workspaces() {
  const [q, setQ] = useState(""), find = useDeferredValue(q), list = useApi<W[]>(`/admin/workspaces?q=${encodeURIComponent(find)}`);
  return <><div className="mb-6"><h1>Workspaces</h1><p className="mt-2 max-w-[65ch] text-soft">Colleges and trainers. Open one to give or extend a plan, add credits, or pause access.</p></div>
    <input type="search" aria-label="Find a workspace" placeholder="Find a workspace" className="field mb-5 max-w-sm" maxLength={100} value={q} onChange={(e) => setQ(e.target.value)} />
    <Load of={list}>{list.data?.length ? <Table label="Workspaces" head={["Workspace", "Plan", "Seats used", "Credits", "Created"]}>{list.data.map((w) => <tr key={w.id} className="hover:bg-desk">
      <td><Link href={`/app/admin/workspaces/${w.id}`} className="font-medium text-pen hover:underline">{w.name}</Link><span className="block text-base text-soft">{w.kind === "trainer" ? "Trainer" : "Institution"}, {w.members} {w.members === 1 ? "member" : "members"}</span></td>
      <td>{w.plan ? <>{w.plan.name} {validityTag(w.plan)}{w.plan.valid_until && <span className="block text-base text-soft">until {date(w.plan.valid_until)}{w.plan.source === "promotion" ? ", given free" : ""}</span>}</> : validityTag(null)}</td>
      <td className="tabular-nums">{w.seats_used}{w.plan ? ` of ${w.plan.seats}` : ""}</td><td className="tabular-nums">{num(w.credits)}</td><td>{date(w.created_at)}</td></tr>)}</Table>
      : <Empty title="No workspaces found">Workspaces appear here when a college or trainer creates one.</Empty>}</Load></>;
}
