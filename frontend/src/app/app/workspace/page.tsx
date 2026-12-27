"use client";
import { Plus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Documents } from "@/components/documents";
import { SubscriptionPanel } from "@/components/subscription";
import { Button, Dialog, Empty, Load, Meter, Notice, Page, Pick, RankBars, Table, Tabs, Tag, Text, useAction, useToast } from "@/components/ui";
import { api, date, num, plural, refresh, useApi, useMe, type Cover } from "@/lib/api";

type Org = { id: string; name: string; role: "admin" | "trainer"; seats: { used: number; total: number }; credits: { balance: number; allowance: number }; cohorts: { id: string; name: string; trainer_id: string | null; members: number; assistant_ids: string[] }[]; members: { user_id: string; name: string; email: string; role: string; has_seat: boolean; cohort_ids: string[] }[]; invitations: { id: string; email: string; role: string }[]; assistants: { id: string; name: string; cover: Cover }[] };
type Stats = { active: number; learners: { user_id: string; name: string; replies: number; credits: number; last_active: string | null; checks: number; average: number | null; topics_done: number }[]; assistants: { name: string; replies: number }[]; cohorts: { name: string; members: number; active: number }[] };
type Tab = "cohorts" | "people" | "progress" | "documents" | "plan";

export default function Workspace() {
  const me = useMe(), orgs = (me.data?.organizations ?? []).filter((o) => o.role !== "learner");
  const [pick, setPick] = useState(""), [tab, setTab] = useState<Tab>("cohorts"), id = pick || orgs[0]?.id;
  if (!me.data) return null;
  if (!id) return <CreateOrg kind={me.data.account_type === "trainer" ? "trainer" : "institution"} />;
  return <Manage key={id} id={id} tab={tab} setTab={setTab} me={me.data.id} switcher={orgs.length > 1 && <select aria-label="Workspace" className="field w-auto!" value={id} onChange={(e) => setPick(e.target.value)}>{orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>} />;
}

function CreateOrg({ kind }: { kind: string }) {
  const [name, set] = useState(""), { busy, run } = useAction();
  return <Page title="Set up your workspace" lead="A workspace holds your learners, cohorts, course material and seats."><form className="max-w-md space-y-5" onSubmit={(e) => { e.preventDefault(); run("c", async () => { await api("/organizations", { body: { name, kind } }); await refresh("/users/me"); }, "Workspace created"); }}><Text label="Name of your institution or training business" required minLength={2} maxLength={160} value={name} onChange={(e) => set(e.target.value)} /><Button type="submit" busy={!!busy}>Create workspace</Button></form></Page>;
}

function Manage({ id, tab, setTab, me, switcher }: { id: string; tab: Tab; setTab: (t: Tab) => void; me: string; switcher: React.ReactNode }) {
  const org = useApi<Org>(`/organizations/${id}`), o = org.data, admin = o?.role === "admin";
  const tabs: [Tab, string][] = [["cohorts", "Cohorts"], ["people", "People"], ["progress", "Progress"], ["documents", "Documents"], ...(admin ? [["plan", "Plan"] as [Tab, string]] : [])];
  return <Page title={o?.name ?? "Workspace"} action={switcher} wide><Load of={org}>{o && <>
    <div className="mb-8 flex flex-wrap items-center gap-x-10 gap-y-5"><Tabs label="Workspace section" value={tab} onChange={setTab} options={tabs} /><div className="flex gap-10 text-base"><div className="w-36"><p className="mb-1">{o.seats.used} of {plural(o.seats.total, "seat")}</p><Meter value={Math.max(0, o.seats.total - o.seats.used)} max={o.seats.total} label="Seats left" /></div><div className="w-44"><p className="mb-1">{num(o.credits.balance)} credits left</p><Meter value={o.credits.balance} max={o.credits.allowance} label="Shared credits left" /></div></div></div>
    {o.seats.total === 0 && tab !== "plan" && <div className="mb-8"><Notice tone="warn" action={admin ? <Button size="sm" onClick={() => setTab("plan")}>Choose a plan</Button> : undefined}>This workspace has no active plan, so learners can't use its assistants yet.</Notice></div>}
    {tab === "cohorts" && <Cohorts o={o} saved={() => org.mutate()} />}{tab === "people" && <People o={o} me={me} saved={() => org.mutate()} />}{tab === "progress" && <Progress id={id} />}{tab === "documents" && <Documents org={id} />}{tab === "plan" && admin && <SubscriptionPanel org={id} />}
  </>}</Load></Page>;
}

function Cohorts({ o, saved }: { o: Org; saved: () => void }) {
  const { busy, run } = useAction(), [open, setOpen] = useState(false), [name, setName] = useState(""), [trainer, setTrainer] = useState(""), [gone, setGone] = useState<string | null>(null);
  const trainers = o.members.filter((m) => m.role !== "learner"), who = (t: string | null) => o.members.find((m) => m.user_id === t)?.name;
  return <>
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><p className="max-w-[60ch] text-soft">Choose which assistants each cohort can open. Learners see them on their shelf straight away.</p><Button onClick={() => setOpen(true)}><Plus />New cohort</Button></div>
    {o.cohorts.length === 0 ? <Empty title="No cohorts yet">Create one for each batch or class, then invite its learners.</Empty> : <ul className="divide-y divide-rule border-y border-edge">{o.cohorts.map((c) => <li key={c.id} className="grid grid-cols-1 gap-x-10 gap-y-3 py-6 lg:grid-cols-[16rem_1fr_auto]"><div><h3 className="text-xl">{c.name}</h3><p className="text-soft">{plural(c.members, "learner")}{who(c.trainer_id) && `, taught by ${who(c.trainer_id)}`}</p></div>
      <CohortAssistants o={o} c={c} saved={saved} />
      <Button kind="quiet" size="icon" aria-label={`Delete ${c.name}`} onClick={() => setGone(c.id)}><Trash2 /></Button></li>)}</ul>}
    <Dialog open={open} onClose={() => setOpen(false)} title="New cohort"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("new", async () => { await api(`/organizations/${o.id}/cohorts`, { body: { name, trainer_id: trainer || null } }); await saved(); }, "Cohort created")) { setOpen(false); setName(""); } }}><Text label="Name" required maxLength={120} placeholder="Data Analytics, January batch" value={name} onChange={(e) => setName(e.target.value)} />{o.role === "admin" && <Pick label="Trainer" value={trainer} onChange={(e) => setTrainer(e.target.value)} hint="Trainers see only the cohorts they teach."><option value="">No trainer yet</option>{trainers.map((t) => <option key={t.user_id} value={t.user_id}>{t.name}</option>)}</Pick>}<Button type="submit" busy={busy === "new"}>Create cohort</Button></form></Dialog>
    <Dialog open={!!gone} onClose={() => setGone(null)} title="Delete this cohort?"><p className="mb-5 text-soft">Its learners stay in the workspace but lose the assistants this cohort gave them.</p><Button kind="danger" busy={busy === "del"} onClick={async () => { if (await run("del", async () => { await api(`/organizations/${o.id}/cohorts/${gone}`, { method: "DELETE" }); await saved(); }, "Cohort deleted")) setGone(null); }}>Delete cohort</Button></Dialog>
  </>;
}

/** Ticks respond at once. The whole list is sent each time, in order, so quick clicks can't undo each other. */
function CohortAssistants({ o, c, saved }: { o: Org; c: Org["cohorts"][0]; saved: () => void }) {
  const toast = useToast(), [ids, setIds] = useState(c.assistant_ids), queue = useRef(Promise.resolve());
  const toggle = (a: string) => {
    const next = ids.includes(a) ? ids.filter((x) => x !== a) : [...ids, a];
    setIds(next);
    queue.current = queue.current.then(() => api(`/organizations/${o.id}/cohorts/${c.id}/assistants`, { method: "PUT", body: { assistant_ids: next } })).then(saved, (e) => { toast(e.message, true); setIds(c.assistant_ids); });
  };
  return <fieldset className="flex flex-wrap gap-2"><legend className="sr-only">Assistants for {c.name}</legend>{o.assistants.map((a) => { const on = ids.includes(a.id); return <label key={a.id} className={`flex min-h-10 items-center gap-2 rounded-md border px-3 has-focus-visible:outline-3 has-focus-visible:outline-pen ${on ? "border-pen bg-pen-wash font-medium" : "border-rule text-soft hover:border-edge"}`}><input type="checkbox" className="size-4 accent-pen" checked={on} onChange={() => toggle(a.id)} />{a.name}</label>; })}</fieldset>;
}

function People({ o, me, saved }: { o: Org; me: string; saved: () => void }) {
  const { busy, run } = useAction(), admin = o.role === "admin", [open, setOpen] = useState(false), [emails, setEmails] = useState(""), [role, setRole] = useState("learner"), [cohort, setCohort] = useState(o.cohorts[0]?.id ?? ""), [gone, setGone] = useState<Org["members"][0] | null>(null);
  const patch = (u: string, body: object, done?: string) => run(u, async () => { await api(`/organizations/${o.id}/members/${u}`, { method: "PATCH", body }); await saved(); }, done);
  const list = emails.split(/[\s,;]+/).filter(Boolean);
  return <>
    <div className="mb-5 flex justify-end"><Button onClick={() => { setCohort(cohort || (o.cohorts[0]?.id ?? "")); setOpen(true); }}><Plus />Invite people</Button></div>
    <Table label="People" head={["Name", "Role", "Cohorts", "Seat", ""]}>{o.members.map((m) => <tr key={m.user_id}><td><span className="block font-medium">{m.name}{m.user_id === me && " (you)"}</span><span className="text-base text-soft">{m.email}</span></td>
      <td>{admin ? <select aria-label={`Role for ${m.name}`} className="field min-h-9! w-32! py-1!" value={m.role} disabled={busy === m.user_id} onChange={(e) => patch(m.user_id, { role: e.target.value }, "Role changed")}><option value="learner">Learner</option><option value="trainer">Trainer</option><option value="admin">Admin</option></select> : <span className="capitalize">{m.role}</span>}</td>
      <td>{m.role === "learner" ? <span className="flex flex-wrap gap-x-4">{o.cohorts.map((c) => <label key={c.id} className="flex items-center gap-1.5 whitespace-nowrap"><input type="checkbox" className="size-4 accent-pen" checked={m.cohort_ids.includes(c.id)} disabled={busy === m.user_id} onChange={(e) => patch(m.user_id, { cohort_ids: e.target.checked ? [...m.cohort_ids, c.id] : m.cohort_ids.filter((x) => x !== c.id) })} />{c.name}</label>)}</span> : <span className="text-soft">{o.cohorts.filter((c) => c.trainer_id === m.user_id).map((c) => c.name).join(", ")}</span>}</td>
      <td>{admin ? <input type="checkbox" aria-label={`Seat for ${m.name}`} className="size-5 accent-pen" checked={m.has_seat} disabled={busy === m.user_id} onChange={(e) => patch(m.user_id, { has_seat: e.target.checked }, e.target.checked ? "Seat given" : "Seat freed")} /> : m.has_seat ? "Yes" : "No"}</td><td className="text-right">{admin && m.user_id !== me && <Button kind="quiet" size="icon" aria-label={`Remove ${m.name}`} onClick={() => setGone(m)}><Trash2 /></Button>}</td></tr>)}</Table>
    {o.invitations.length > 0 && <section className="mt-10"><h2 className="mb-3">Waiting for a reply</h2><ul className="max-w-2xl divide-y divide-rule border-y border-rule">{o.invitations.map((i) => <li key={i.id} className="flex min-h-12 items-center justify-between gap-4"><span>{i.email} <span className="text-soft">as {i.role}</span></span>{admin && <Button kind="quiet" size="sm" onClick={() => run(i.id, async () => { await api(`/organizations/${o.id}/invitations/${i.id}`, { method: "DELETE" }); await saved(); }, "Invitation withdrawn")}>Withdraw</Button>}</li>)}</ul></section>}
    <Dialog open={open} onClose={() => setOpen(false)} title="Invite people"><form className="space-y-5" onSubmit={async (e) => { e.preventDefault(); if (await run("invite", async () => { await api(`/organizations/${o.id}/invitations`, { body: { emails: list, role, cohort_id: role === "learner" ? cohort || null : null } }); await saved(); }, `${plural(list.length, "invitation")} sent`)) { setOpen(false); setEmails(""); } }}>
      <div><label htmlFor="emails" className="mb-1 block font-semibold">Email addresses</label><textarea id="emails" required rows={4} className="field" value={emails} onChange={(e) => setEmails(e.target.value)} placeholder="One on each line, or separated by commas" /></div>
      {admin && <Pick label="Role" value={role} onChange={(e) => setRole(e.target.value)}><option value="learner">Learner</option><option value="trainer">Trainer</option><option value="admin">Admin</option></Pick>}{role === "learner" && <Pick label="Cohort" value={cohort} required={!admin} onChange={(e) => setCohort(e.target.value)}>{admin && <option value="">No cohort yet</option>}{o.cohorts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Pick>}
      <p className="text-soft">Each person who joins takes a seat. You have {Math.max(0, o.seats.total - o.seats.used)} free.</p><Button type="submit" busy={busy === "invite"}>Send {plural(list.length || 1, "invitation")}</Button></form></Dialog>
    <Dialog open={!!gone} onClose={() => setGone(null)} title={`Remove ${gone?.name}?`}><p className="mb-5 text-soft">They lose access to this workspace and its documents. Their own account and chats stay with them.</p><Button kind="danger" busy={busy === "rm"} onClick={async () => { if (await run("rm", async () => { await api(`/organizations/${o.id}/members/${gone!.user_id}`, { method: "DELETE" }); await saved(); }, "Person removed")) setGone(null); }}>Remove from workspace</Button></Dialog>
  </>;
}

function Progress({ id }: { id: string }) {
  const s = useApi<Stats>(`/organizations/${id}/analytics`), d = s.data;
  return <Load of={s}>{d && (d.learners.length === 0 ? <Empty title="No learners yet">Invite learners and their progress appears here.</Empty> : <>
    <p className="mb-7 text-lg"><b className="text-3xl tabular-nums">{d.active}</b> of {plural(d.learners.length, "learner")} active in the last 30 days</p>
    <div className="mb-12 grid grid-cols-1 gap-12 lg:grid-cols-2"><section><h2 className="mb-5">Active learners by cohort</h2><ul className="space-y-3">{d.cohorts.map((c) => <li key={c.name}><div className="flex justify-between"><span>{c.name}</span><span className="tabular-nums">{c.active} of {c.members}</span></div><div className="mt-1 h-2 rounded-full bg-rule"><div className="h-2 rounded-full bg-pen" style={{ width: `${c.members ? (100 * c.active) / c.members : 0}%` }} /></div></li>)}</ul></section><section><h2 className="mb-5">Replies by assistant</h2><RankBars unit="replies" rows={d.assistants.map((a) => ({ name: a.name, value: a.replies }))} /></section></div>
    <Table label="Learners" head={["Learner", "Topics done", "Checks", "Average score", "Replies", "Last active"]}>{d.learners.map((l) => <tr key={l.user_id} className="tabular-nums"><td className="font-medium">{l.name}</td><td>{l.topics_done}</td><td>{l.checks}</td><td>{l.average === null ? <span className="text-soft">None yet</span> : l.average < 60 ? <Tag tone="warn">{l.average}%, may need help</Tag> : `${l.average}%`}</td><td>{l.replies}</td><td>{l.last_active ? date(l.last_active) : <span className="text-soft">Not yet</span>}</td></tr>)}</Table>
    <p className="mt-5 max-w-[65ch] text-soft">Chats stay private to each learner. You see activity and scores, and learners are told this when they join.</p></>)}</Load>;
}
