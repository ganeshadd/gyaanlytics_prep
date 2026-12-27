"use client";
import { PlanSummary, RenewBanner } from "./validity";
import { Bell, BookOpen, Building2, CircleCheckBig, CircleHelp, FileUser, Files, History, LibraryBig, LogOut, Menu, Moon, Settings, ShieldCheck, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, dateTime, refresh, useApi, useMe, useSite, type Cover } from "@/lib/api";
import { Logo } from "./book";
import { Button, Meter, Notice, Spinner } from "./ui";

type Chat = { id: string; title: string; updated_at: string; assistant: { name: string; slug: string; cover: Cover } };
const main = [["/app", "Assistants", LibraryBig], ["/app/resume", "Resume", FileUser], ["/app/documents", "Documents", Files], ["/app/learn", "Learn", BookOpen], ["/app/checks", "Checks", CircleCheckBig]] as const;

function NavLink({ href, icon: Icon, children, on }: { href: string; icon: typeof Bell; children: ReactNode; on: boolean }) {
  return <Link href={href} aria-current={on ? "page" : undefined} className={`flex min-h-10 items-center gap-3 rounded-md px-3 font-medium [&_svg]:size-5 ${on ? "bg-pen text-pen-ink" : "hover:bg-pen-wash"}`}><Icon />{children}</Link>;
}

function ThemeButton() {
  const [dark, set] = useState(false);
  useEffect(() => set(document.documentElement.dataset.theme === "dark"), []);
  const flip = () => { const next = dark ? "light" : "dark"; document.documentElement.dataset.theme = next; try { localStorage.setItem("theme", next); } catch {} set(!dark); };
  return <Button kind="quiet" size="icon" onClick={flip} aria-label={dark ? "Use the light theme" : "Use the dark theme"}>{dark ? <Sun /> : <Moon />}</Button>;
}

function Bells({ unread }: { unread: number }) {
  const [open, set] = useState(false);
  const list = useApi<{ id: string; title: string; body: string; link: string; read: boolean; created_at: string }[]>(open ? "/notifications" : null);
  async function toggle() { set(!open); if (!open && unread) { await api("/notifications/read", { method: "POST" }); refresh("/users/me"); } }
  useEffect(() => { if (!open) return; const close = (e: KeyboardEvent) => e.key === "Escape" && set(false); addEventListener("keydown", close); return () => removeEventListener("keydown", close); }, [open]);
  return (
    <div className="relative">
      <Button kind="quiet" size="icon" onClick={toggle} aria-expanded={open} aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}><Bell />{unread > 0 && <span className="absolute top-1.5 right-1.5 size-2.5 rounded-full bg-margin" />}</Button>
      {open && <><button type="button" tabIndex={-1} aria-label="Close notifications" className="fixed inset-0 z-30 cursor-default" onClick={() => set(false)} />
        <div className="absolute bottom-12 left-0 z-40 max-h-96 w-80 overflow-y-auto rounded-lg border border-edge bg-page max-md:fixed max-md:inset-x-3 max-md:top-16 max-md:bottom-auto max-md:w-auto">
          {!list.data ? <div className="p-5"><Spinner /></div> : list.data.length === 0 ? <p className="p-5 text-soft">Nothing new. Plan reminders and credit warnings appear here.</p> :
            <ul className="divide-y divide-rule">{list.data.map((n) => <li key={n.id}><Link href={n.link || "/app"} onClick={() => set(false)} className="block px-4 py-3 hover:bg-desk"><p className="font-semibold">{n.title}</p><p className="text-base text-soft">{n.body}</p><p className="mt-1 text-[0.9375rem] text-soft">{dateTime(n.created_at)}</p></Link></li>)}</ul>}
        </div></>}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname(), me = useMe(), site = useSite();
  const chats = useApi<Chat[]>(me.data ? "/conversations" : null);
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  useEffect(() => { if (me.error && (me.error.status === 401)) window.location.replace(`/login?next=${encodeURIComponent(path)}`); }, [me.error, path]);

  if (me.error && me.error.status !== 401) return <div className="mx-auto max-w-xl px-6 py-24"><Notice tone="bad" action={<Button kind="plain" size="sm" onClick={() => me.mutate()}>Try again</Button>}>{me.error.message}</Notice></div>;
  if (!me.data) return <div className="grid min-h-dvh place-items-center text-soft" role="status"><span className="flex items-center gap-3"><Spinner />Loading</span></div>;
  const u = me.data, on = (h: string) => (h === "/app" ? path === "/app" : path.startsWith(h));
  const team = u.organizations.some((o) => o.role !== "learner") || ["trainer", "institution"].includes(u.account_type);

  const nav = (
    <>
      <div className="flex items-center justify-between px-5 pt-5 pb-4"><Link href="/app" aria-label="Your assistants" className="flex"><Logo /></Link><Button kind="quiet" size="icon" className="md:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X /></Button></div>
      <nav aria-label="Main" className="space-y-0.5 px-3">
        {main.map(([h, t, I]) => <NavLink key={h} href={h} icon={I} on={on(h)}>{t}</NavLink>)}
        {team && <NavLink href="/app/workspace" icon={Building2} on={on("/app/workspace")}>Workspace</NavLink>}
        <NavLink href="/app/help" icon={CircleHelp} on={on("/app/help")}>Help</NavLink>
        {u.is_platform_admin && <NavLink href="/app/admin" icon={ShieldCheck} on={on("/app/admin")}>Administration</NavLink>}
      </nav>
      <div className="mt-6 flex min-h-0 flex-1 flex-col px-3">
        <div className="flex items-center justify-between pl-3"><h2 className="text-base font-semibold" style={{ fontStretch: "100%" }}>Recent chats</h2><Link href="/app/chats" className="flex min-h-9 items-center gap-1.5 rounded-md px-2 text-base text-soft hover:text-ink [&_svg]:size-4"><History />See all</Link></div>
        <ul className="min-h-0 flex-1 overflow-y-auto pb-3">
          {chats.data?.length === 0 && <li className="px-3 py-1 text-base text-soft">Open an assistant to start your first chat.</li>}
          {chats.data?.slice(0, 20).map((c) => <li key={c.id}><Link href={`/app/chat/${c.id}`} aria-current={path.endsWith(c.id) ? "page" : undefined} title={c.title} className={`flex min-h-9 items-center gap-2.5 rounded-md px-3 text-base ${path.endsWith(c.id) ? "bg-pen-wash font-semibold" : "hover:bg-pen-wash"}`}><span aria-hidden className={`book-${c.assistant.cover} h-4 w-1.5 shrink-0 rounded-[1px]`} /><span className="truncate">{c.title}</span></Link></li>)}
        </ul>
      </div>
      <div className="border-t border-rule p-4">
        <Link href="/app/usage" className="-mx-1 block rounded-md px-1 py-1 hover:bg-pen-wash"><Meter value={u.credits.balance} max={u.credits.allowance} label="Credits left" /><span className="mt-1.5 block"><PlanSummary u={u} /></span></Link>
        <div className="mt-3 flex items-center gap-0.5"><Link href="/app/settings" className="flex min-h-10 min-w-0 flex-1 items-center gap-2 rounded-md px-2 font-medium hover:bg-pen-wash [&_svg]:size-5 [&_svg]:shrink-0"><Settings /><span className="truncate" title={u.name}>{u.name.split(" ")[0]}</span></Link>
          <Bells unread={u.unread} /><ThemeButton /><Button kind="quiet" size="icon" aria-label="Log out" onClick={async () => { await api("/auth/logout", { method: "POST" }).catch(() => {}); window.location.assign("/login"); }}><LogOut /></Button></div>
      </div>
    </>
  );

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <a href="#main" className="sr-only z-50 rounded-md bg-pen px-4 py-2 text-pen-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
      <aside className="hidden w-72 shrink-0 flex-col border-r border-rule bg-desk md:flex">{nav}</aside>
      <div className="flex items-center justify-between border-b border-rule bg-desk px-4 py-2 md:hidden"><Link href="/app" aria-label="Your assistants" className="flex"><Logo /></Link><Button kind="quiet" size="icon" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(true)}><Menu /></Button></div>
      {open && <div className="fixed inset-0 z-40 flex md:hidden"><button type="button" aria-label="Close menu" className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} /><aside className="relative flex w-[min(20rem,88vw)] flex-col bg-desk">{nav}</aside></div>}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {site.data?.maintenance && <p role="status" className="border-b border-rule bg-wrong-wash px-4 py-1.5 text-center text-base text-wrong">{site.data.maintenance_message}{u.is_platform_admin && " Administrators can still use the assistants."}</p>}
        {site.data?.announcement && <p role="status" className="border-b border-rule bg-pen-wash px-4 py-1.5 text-center text-base">{site.data.announcement}</p>}
        <RenewBanner u={u} />
        {u.demo_engine && <p className="border-b border-rule bg-warn-wash px-4 py-1.5 text-center text-base text-warn">Demo mode: replies are scripted samples until a model is connected.</p>}
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto outline-none">{children}</main>
      </div>
      <nav aria-label="Main" className="grid grid-cols-5 border-t border-rule bg-desk pb-[env(safe-area-inset-bottom)] md:hidden">{main.map(([h, t, I]) => <Link key={h} href={h} aria-current={on(h) ? "page" : undefined} className={`flex min-h-14 flex-col items-center justify-center gap-0.5 text-[0.8125rem] leading-none [&_svg]:size-5 ${on(h) ? "font-semibold text-pen" : "text-soft"}`}><I />{t}</Link>)}</nav>
    </div>
  );
}
