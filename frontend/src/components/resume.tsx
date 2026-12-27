"use client";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import type { ReactNode } from "react";
import { Button, Field, Text } from "@/components/ui";

export type Contact = { name: string; email: string; phone: string; location: string; links: string[] };
export type Job = { id: string; title: string; company: string; location: string; start: string; end: string; bullets: string[] };
export type Project = { id: string; name: string; link: string; bullets: string[] };
export type School = { id: string; degree: string; school: string; year: string; score: string };
export type Profile = { contact: Contact; headline: string; summary: string; experience: Job[]; projects: Project[]; education: School[]; skills: string[]; certifications: string[] };
export type Flag = { where: string; text: string; problem: string };
export type Check = { ok: boolean; text: string };
export type Match = { score: number | null; matched: string[]; unsupported: string[]; missing_must: string[]; missing_nice: string[] };
export type ResumeFull = { id: string; title: string; score: number | null; jd: string; analysis: { role: string; company: string; must_have: string[]; nice_to_have: string[] }; content: Profile; flags: Flag[]; match: Match; checks: Check[]; created_at: string; updated_at: string };
export type Career = { profile: Profile; updated_at: string | null; builder: { available: boolean; allowed: boolean; min_tier: number }; practice: boolean; demo: boolean };

export function scoreTone(s: number | null) { return s === null ? "plain" as const : s >= 70 ? "good" as const : s >= 45 ? "warn" as const : "bad" as const; }

/** Drops the empty lines and items people leave while typing, before saving. */
export function clean(p: Profile): Profile {
  const lines = (xs: string[]) => xs.map((x) => x.trim()).filter(Boolean);
  return { ...p, contact: { ...p.contact, links: lines(p.contact.links) }, skills: lines(p.skills), certifications: lines(p.certifications),
    experience: p.experience.map((j) => ({ ...j, bullets: lines(j.bullets) })), projects: p.projects.map((x) => ({ ...x, bullets: lines(x.bullets) })) };
}

const fresh = () => Math.random().toString(36).slice(2, 10);

function Group({ title, lead, children, add }: { title: string; lead?: string; children: ReactNode; add?: ReactNode }) {
  return <section className="border-t border-rule pt-6"><div className="mb-4 flex flex-wrap items-end justify-between gap-3"><div><h2>{title}</h2>{lead && <p className="mt-1 max-w-[62ch] text-soft">{lead}</p>}</div>{add}</div>{children}</section>;
}

function Lines({ label, hint, value, onChange, rows = 4, sep = "\n" }: { label: string; hint?: string; value: string[]; onChange: (v: string[]) => void; rows?: number; sep?: string }) {
  return <Field label={label} hint={hint} className="sm:col-span-2">{(p) => <textarea {...p} rows={rows} className="field" value={value.join(sep)} onChange={(e) => onChange(e.target.value.split(sep))} />}</Field>;
}

function Entry({ i, count, label, move, remove, children }: { i: number; count: number; label: string; move: (from: number, to: number) => void; remove: () => void; children: ReactNode }) {
  return <li className="rounded-lg bg-desk p-4 sm:p-5">
    <div className="mb-3 flex items-center justify-between gap-2"><p className="font-semibold">{label}</p><div className="flex gap-1">
      <Button kind="quiet" size="icon" aria-label={`Move ${label} up`} disabled={i === 0} onClick={() => move(i, i - 1)}><ArrowUp /></Button>
      <Button kind="quiet" size="icon" aria-label={`Move ${label} down`} disabled={i === count - 1} onClick={() => move(i, i + 1)}><ArrowDown /></Button>
      <Button kind="quiet" size="icon" aria-label={`Remove ${label}`} onClick={remove}><Trash2 /></Button></div></div>
    <div className="grid gap-4 sm:grid-cols-2">{children}</div></li>;
}

function moved<T>(xs: T[], from: number, to: number) { const c = [...xs]; const [x] = c.splice(from, 1); c.splice(to, 0, x); return c; }

export function ProfileEditor({ value: p, onChange, contact = true }: { value: Profile; onChange: (p: Profile) => void; contact?: boolean }) {
  const set = (patch: Partial<Profile>) => onChange({ ...p, ...patch });
  const job = (i: number, patch: Partial<Job>) => set({ experience: p.experience.map((j, k) => (k === i ? { ...j, ...patch } : j)) });
  const proj = (i: number, patch: Partial<Project>) => set({ projects: p.projects.map((x, k) => (k === i ? { ...x, ...patch } : x)) });
  const school = (i: number, patch: Partial<School>) => set({ education: p.education.map((x, k) => (k === i ? { ...x, ...patch } : x)) });
  const c = p.contact, setC = (patch: Partial<Contact>) => set({ contact: { ...c, ...patch } });
  return <div className="grid gap-8">
    {contact && <Group title="Contact details" lead="These go on the resume but are never sent to the AI.">
      <div className="grid gap-4 sm:grid-cols-2">
        <Text label="Full name" autoComplete="name" maxLength={80} value={c.name} onChange={(e) => setC({ name: e.target.value })} />
        <Text label="Email" type="email" autoComplete="email" maxLength={120} value={c.email} onChange={(e) => setC({ email: e.target.value })} />
        <Text label="Phone" type="tel" autoComplete="tel" maxLength={30} value={c.phone} onChange={(e) => setC({ phone: e.target.value })} />
        <Text label="City" autoComplete="address-level2" maxLength={80} value={c.location} onChange={(e) => setC({ location: e.target.value })} />
        <Lines label="Links" hint="One per line, up to four: LinkedIn, GitHub, portfolio." rows={3} value={c.links} onChange={(links) => setC({ links })} />
      </div></Group>}
    <Group title="About you">
      <div className="grid gap-4 sm:grid-cols-2">
        <Text wrap="sm:col-span-2" label="Headline" maxLength={120} placeholder="Data analyst moving into generative AI" value={p.headline} onChange={(e) => set({ headline: e.target.value })} />
        <Field label="Summary" hint="Two or three sentences. Each resume rewrites it for the job." className="sm:col-span-2">{(f) => <textarea {...f} rows={4} maxLength={1500} className="field" value={p.summary} onChange={(e) => set({ summary: e.target.value })} />}</Field>
      </div></Group>
    <Group title="Experience" lead="Every job, internship and freelance project. Put figures you can stand behind in the bullets: the builder never adds new ones."
      add={<Button kind="plain" size="sm" onClick={() => set({ experience: [...p.experience, { id: fresh(), title: "", company: "", location: "", start: "", end: "", bullets: [] }] })}><Plus />Add a job</Button>}>
      {p.experience.length ? <ul className="grid gap-4">{p.experience.map((j, i) => <Entry key={j.id} i={i} count={p.experience.length} label={j.title || `Job ${i + 1}`} move={(a, b) => set({ experience: moved(p.experience, a, b) })} remove={() => set({ experience: p.experience.filter((_, k) => k !== i) })}>
        <Text label="Job title" maxLength={100} value={j.title} onChange={(e) => job(i, { title: e.target.value })} />
        <Text label="Company" maxLength={100} value={j.company} onChange={(e) => job(i, { company: e.target.value })} />
        <Text label="Started" placeholder="Jun 2023" maxLength={20} value={j.start} onChange={(e) => job(i, { start: e.target.value })} />
        <Text label="Ended" placeholder="Present" maxLength={20} value={j.end} onChange={(e) => job(i, { end: e.target.value })} />
        <Text wrap="sm:col-span-2" label="Location" maxLength={80} value={j.location} onChange={(e) => job(i, { location: e.target.value })} />
        <Lines label="What you did" hint="One point per line, up to 12. Include the tools and the results." rows={5} value={j.bullets} onChange={(bullets) => job(i, { bullets })} />
      </Entry>)}</ul> : <p className="text-soft">No jobs yet. Students can skip this and add projects instead.</p>}</Group>
    <Group title="Projects" add={<Button kind="plain" size="sm" onClick={() => set({ projects: [...p.projects, { id: fresh(), name: "", link: "", bullets: [] }] })}><Plus />Add a project</Button>}>
      {p.projects.length ? <ul className="grid gap-4">{p.projects.map((x, i) => <Entry key={x.id} i={i} count={p.projects.length} label={x.name || `Project ${i + 1}`} move={(a, b) => set({ projects: moved(p.projects, a, b) })} remove={() => set({ projects: p.projects.filter((_, k) => k !== i) })}>
        <Text label="Name" maxLength={100} value={x.name} onChange={(e) => proj(i, { name: e.target.value })} />
        <Text label="Link" maxLength={200} placeholder="github.com/you/project" value={x.link} onChange={(e) => proj(i, { link: e.target.value })} />
        <Lines label="What it does and how you built it" hint="One point per line, up to six." rows={3} value={x.bullets} onChange={(bullets) => proj(i, { bullets })} />
      </Entry>)}</ul> : <p className="text-soft">No projects yet.</p>}</Group>
    <Group title="Education" add={<Button kind="plain" size="sm" onClick={() => set({ education: [...p.education, { id: fresh(), degree: "", school: "", year: "", score: "" }] })}><Plus />Add education</Button>}>
      {p.education.length ? <ul className="grid gap-4">{p.education.map((x, i) => <Entry key={x.id} i={i} count={p.education.length} label={x.degree || `Education ${i + 1}`} move={(a, b) => set({ education: moved(p.education, a, b) })} remove={() => set({ education: p.education.filter((_, k) => k !== i) })}>
        <Text label="Degree" maxLength={120} placeholder="B.Tech, Computer Science" value={x.degree} onChange={(e) => school(i, { degree: e.target.value })} />
        <Text label="College or school" maxLength={120} value={x.school} onChange={(e) => school(i, { school: e.target.value })} />
        <Text label="Year" maxLength={20} value={x.year} onChange={(e) => school(i, { year: e.target.value })} />
        <Text label="Grade" maxLength={40} placeholder="8.4 CGPA" value={x.score} onChange={(e) => school(i, { score: e.target.value })} />
      </Entry>)}</ul> : <p className="text-soft">No education yet.</p>}</Group>
    <Group title="Skills and certificates">
      <div className="grid gap-4 sm:grid-cols-2">
        <Lines label="Skills" hint="Separate with commas. List only what you could discuss in an interview." rows={3} sep="," value={p.skills} onChange={(skills) => set({ skills })} />
        <Lines label="Certificates" hint="One per line." rows={3} value={p.certifications} onChange={(certifications) => set({ certifications })} />
      </div></Group>
  </div>;
}

/** The resume as it prints. One column and standard headings, because ATS software reads that layout most reliably. */
export function ResumeSheet({ p }: { p: Profile }) {
  const c = p.contact, line = [c.location, c.phone, c.email, ...c.links].filter(Boolean);
  const H = ({ children }: { children: ReactNode }) => <h2 className="mt-4 mb-1 border-b border-neutral-400 pb-0.5 text-[1.05em] font-bold">{children}</h2>;
  return <article className="resume-sheet print-only mx-auto w-full max-w-[52rem] bg-white p-6 text-[0.9rem] leading-snug text-black shadow-sm ring-1 ring-black/10 sm:p-10" style={{ fontFamily: "Calibri, Carlito, Arial, Helvetica, sans-serif" }}>
    <header className="text-center"><p className="text-[1.6em] font-bold">{c.name || "Your name"}</p>{line.length > 0 && <p className="mt-0.5 text-[0.9em]">{line.join("  |  ")}</p>}{p.headline && <p className="mt-1.5 font-semibold">{p.headline}</p>}</header>
    {p.summary && <><H>Summary</H><p>{p.summary}</p></>}
    {p.skills.length > 0 && <><H>Skills</H><p>{p.skills.join(", ")}</p></>}
    {p.experience.length > 0 && <><H>Experience</H>{p.experience.map((j) => <div key={j.id} className="mb-2"><p><b>{[j.title, j.company].filter(Boolean).join(" – ")}</b>{(j.location || j.start) && <span>{"  |  "}{[j.location, [j.start, j.end].filter(Boolean).join(" – ")].filter(Boolean).join(", ")}</span>}</p>
      <ul className="list-disc pl-5">{j.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul></div>)}</>}
    {p.projects.length > 0 && <><H>Projects</H>{p.projects.map((x) => <div key={x.id} className="mb-2"><p><b>{x.name}</b>{x.link && <span>{"  |  "}{x.link}</span>}</p><ul className="list-disc pl-5">{x.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul></div>)}</>}
    {p.education.length > 0 && <><H>Education</H>{p.education.map((e) => <p key={e.id}><b>{[e.degree, e.school].filter(Boolean).join(", ")}</b>{(e.year || e.score) && <span>{"  |  "}{[e.year, e.score].filter(Boolean).join(", ")}</span>}</p>)}</>}
    {p.certifications.length > 0 && <><H>Certifications</H><ul className="list-disc pl-5">{p.certifications.map((x) => <li key={x}>{x}</li>)}</ul></>}
  </article>;
}
