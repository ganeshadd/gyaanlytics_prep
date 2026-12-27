"use client";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { Empty, Load, Table, Tag } from "@/components/ui";
import { date, num, useApi } from "@/lib/api";

type U = { id: string; name: string; email: string; status: string; verified: boolean; admin: boolean; created_at: string; plan: string | null; plan_status: string | null; period_end: string | null; balance: number };

export default function People() {
  const [q, setQ] = useState(""), find = useDeferredValue(q), users = useApi<U[]>(`/admin/users?q=${encodeURIComponent(find)}`);
  return <><div className="mb-6"><h1>People</h1><p className="mt-2 max-w-[65ch] text-soft">Open a person to see their plan, payments and history, and to handle special cases.</p></div>
    <input type="search" aria-label="Find by name or email" placeholder="Find by name or email" className="field mb-5 max-w-sm" maxLength={100} value={q} onChange={(e) => setQ(e.target.value)} />
    <Load of={users}>{users.data?.length ? <Table label="People" head={["Name", "Plan", "Credits", "Joined"]}>{users.data.map((u) => <tr key={u.id} className="hover:bg-desk"><td><Link href={`/app/admin/people/${u.id}`} className="font-medium text-pen hover:underline">{u.name}</Link> {u.admin && <Tag tone="pen">Admin</Tag>} {u.status === "suspended" && <Tag tone="bad">Suspended</Tag>} {!u.verified && <Tag>Email not confirmed</Tag>}<span className="block text-base text-soft">{u.email}</span></td><td>{u.plan ?? "None"}{u.plan_status === "suspended" && " (suspended)"}{u.period_end && <span className="block text-base text-soft">until {date(u.period_end)}</span>}</td><td className="tabular-nums">{num(u.balance)}</td><td>{date(u.created_at)}</td></tr>)}</Table> : <Empty title="Nobody matches">Check the spelling, or search for part of the email.</Empty>}</Load></>;
}
