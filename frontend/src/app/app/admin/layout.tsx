"use client";
import Link from "next/link";
import { notFound, usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { LinkButton, Notice, Page } from "@/components/ui";
import { useMe } from "@/lib/api";

// [path, label, the permission that opens it]. The server checks the same permissions on every request.
const tabs: [string, string, string][] = [["", "Overview", "dashboard"], ["/people", "People", "people.view"], ["/workspaces", "Workspaces", "workspaces"], ["/support", "Support", "support"],
  ["/payments", "Payments", "payments"], ["/offers", "Offers", "owner"], ["/assistants", "Assistants", "owner"], ["/knowledge", "Knowledge", "owner"], ["/plans", "Plans", "owner"],
  ["/models", "AI models", "owner"], ["/reports", "Reports", "reports"], ["/settings", "Settings", "owner"], ["/audit", "Audit trail", "owner"]];

export default function AdminLayout({ children }: { children: ReactNode }) {
  const me = useMe(), path = usePathname();
  if (!me.data) return null;
  if (!me.data.is_platform_admin) notFound();
  if (!me.data.admin_ready) return <Page title="Administration"><Notice tone="warn" action={<LinkButton size="sm" href="/app/settings">Open settings</LinkButton>}>Turn on two-step login, then log in with a code to open administration. It protects your prompts and your customers' accounts.</Notice></Page>;
  const perms = me.data.admin_perms ?? [], shown = tabs.filter(([, , need]) => perms.includes(need));
  const allowed = shown.some(([h]) => h && path.startsWith(`/app/admin${h}`)) || path === "/app/admin";
  return <div className="mx-auto max-w-7xl px-4 py-7 sm:px-8">
    <nav aria-label="Administration" className="mb-8 flex gap-1 overflow-x-auto border-b border-rule">{shown.map(([h, t]) => { const on = h ? path.startsWith(`/app/admin${h}`) : path === "/app/admin"; return <Link key={h} href={`/app/admin${h}`} aria-current={on ? "page" : undefined} className={`-mb-px flex min-h-11 items-center border-b-3 px-3 font-semibold whitespace-nowrap ${on ? "border-pen text-pen" : "border-transparent text-soft hover:text-ink"}`}>{t}</Link>; })}</nav>
    {allowed ? children : <Notice tone="warn">Your role can't open this page. Ask an owner administrator if you need it.</Notice>}
  </div>;
}
