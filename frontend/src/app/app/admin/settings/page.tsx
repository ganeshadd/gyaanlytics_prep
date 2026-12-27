"use client";
import { useEffect, useState, type ReactNode } from "react";
import { Button, Field, LinkButton, Load, Notice, Pick, Text, useAction } from "@/components/ui";
import { api, plural, refresh, rupees, useApi, type Site } from "@/lib/api";
import { STATES } from "@/lib/states";

type S = Site & { reminder_message: string; business_state: string; sac_code: string; invoice_prefix: string };
const Group = ({ title, lead, children }: { title: string; lead: string; children: ReactNode }) => <section className="grid grid-cols-1 gap-x-12 gap-y-4 border-t border-rule py-8 lg:grid-cols-[17rem_minmax(0,40rem)]"><div><h2>{title}</h2><p className="mt-1 text-base text-soft">{lead}</p></div><div className="space-y-5">{children}</div></section>;

type MailCfg = { host: string; port: number; security: "starttls" | "ssl" | "none"; username: string; has_password: boolean; from_name: string; from_address: string; reply_to: string; source: "admin" | "server" };
type Preset = { key: string; label: string; host: string; port: number; security: MailCfg["security"]; help: string };
type MailData = { current: MailCfg; saved: boolean; server: MailCfg; presets: Preset[] };

/** Who emails come from, and through which mail server. Test before saving: the outbox uses it at once. */
function MailSettings() {
  const d = useApi<MailData>("/admin/mail"), { busy, run } = useAction();
  const [f, setF] = useState<(Omit<MailCfg, "has_password" | "source"> & { password: string }) | null>(null), [to, setTo] = useState(""), [tested, setTested] = useState("");
  useEffect(() => { if (d.data && !f) { const { has_password, source, ...c } = d.data.current; setF(c.host ? { ...c, password: "" } : { ...c, host: "smtp.zoho.in", port: 465, security: "ssl", password: "" }); } }, [d.data, f]);
  const preset = d.data?.presets.find((p) => p.host === f?.host);
  const pick = (key: string) => { const p = d.data!.presets.find((x) => x.key === key); if (p) setF({ ...f!, host: p.host, port: p.port, security: p.security, ...(p.host === "mail" ? { username: "", password: "" } : {}) }); };
  const set = (k: keyof NonNullable<typeof f>) => (e: { target: { value: string } }) => setF({ ...f!, [k]: k === "port" ? Number(e.target.value) : e.target.value });
  const cur = d.data?.current, mailbox = f?.host !== "mail";
  return <section className="grid grid-cols-1 gap-x-12 gap-y-4 border-t border-rule py-8 lg:grid-cols-[17rem_minmax(0,40rem)]">
    <div><h2>Email sender</h2><p className="mt-1 text-base text-soft">The address sign-up, password, receipt and reminder emails come from, and the mail server that sends them.</p></div>
    <Load of={d}>{f && cur && <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run("savemail", async () => { await api("/admin/mail", { method: "PUT", body: f }); setF({ ...f, password: "" }); await d.mutate(); }, "Email sender saved"); }}>
      <p className="rounded-md bg-desk p-3">Sending now as <b>{cur.from_name ? `${cur.from_name} <${cur.from_address}>` : cur.from_address || "nobody yet"}</b>{cur.host && <> through <span className="code">{cur.host}</span></>}{cur.source === "server" ? ", from the server's settings." : ", set here."}</p>
      <Pick label="Mail server" value={d.data!.presets.find((p) => p.host === f.host)?.key ?? "other"} onChange={(e) => e.target.value === "other" ? setF({ ...f, host: "" }) : pick(e.target.value)}>
        {d.data!.presets.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}<option value="other">Another mail server</option></Pick>
      {preset && <p className="text-base text-soft">{preset.help}</p>}
      {!preset && <div className="grid gap-4 sm:grid-cols-[1fr_7rem]"><Text label="SMTP server" required placeholder="smtp.example.com" value={f.host} onChange={set("host")} /><Text label="Port" type="number" required value={f.port} onChange={set("port")} /></div>}
      {!preset && <Pick label="Security" value={f.security} onChange={set("security")}><option value="ssl">SSL (usually port 465)</option><option value="starttls">STARTTLS (usually port 587)</option></Pick>}
      {mailbox && <div className="grid gap-4 sm:grid-cols-2">
        <Text label="Username" required autoComplete="off" placeholder="prep@gyaanlytics.com" value={f.username} onChange={set("username")} hint="Usually the mailbox's full address." />
        <Text label="Password or app password" type="password" autoComplete="new-password" required={!(cur.has_password && cur.username === f.username && cur.host === f.host)} placeholder={cur.has_password && cur.username === f.username ? "Saved. Type to replace" : ""} value={f.password} onChange={set("password")} hint="Stored encrypted and never shown again." />
      </div>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Text label="Sender name" maxLength={80} placeholder="Gyaanlytics Prep" value={f.from_name} onChange={set("from_name")} hint="What learners see in their inbox." />
        <Text label="Sender address" type="email" required placeholder="prep@gyaanlytics.com" value={f.from_address} onChange={set("from_address")} hint={mailbox ? "The mailbox's own address, or an alias it's allowed to send as." : "Must be on the domain the DNS records were made for."} />
        <Text wrap="sm:col-span-2" label="Replies go to" type="email" placeholder="support@gyaanlytics.com" value={f.reply_to} onChange={set("reply_to")} hint="Optional. Leave empty to send replies to the sender address." />
      </div>
      <div className="rounded-md border border-edge p-4"><p className="mb-3 font-semibold">Test before saving</p>
        <div className="flex flex-wrap items-end gap-3"><Text wrap="min-w-60 flex-1" label="Send a test to" type="email" placeholder="Your own address" value={to} onChange={(e) => setTo(e.target.value)} />
          <Button kind="plain" busy={busy === "testmail"} onClick={() => run("testmail", async () => { const r = await api<{ to: string }>("/admin/mail/test", { body: { settings: f, to } }); setTested(r.to); })}>Send a test email</Button></div>
        {tested && <div className="mt-3"><Notice tone="good">Sent to {tested}. Check it&apos;s in the inbox, not spam, and that the sender looks right. Then save.</Notice></div>}</div>
      <div className="flex flex-wrap gap-3"><Button type="submit" busy={busy === "savemail"}>Save sender</Button>
        {d.data!.saved && <Button kind="plain" busy={busy === "resetmail"} onClick={() => run("resetmail", async () => { await api("/admin/mail", { method: "DELETE" }); setF(null); setTested(""); await d.mutate(); }, "Using the server's email settings again")}>Use the server&apos;s settings</Button>}</div>
    </form>}</Load>
  </section>;
}

export default function SettingsPage() {
  const s = useApi<S>("/admin/settings"), { busy, run } = useAction(), [f, setF] = useState<S | null>(null), [days, setDays] = useState("");
  const load = (d: S) => { setF(d); setDays(d.reminder_days.join(", ")); };
  useEffect(() => { if (s.data && !f) load(s.data); }, [s.data, f]);
  const set = (k: keyof S) => (e: { target: { value: string } }) => setF({ ...f!, [k]: e.target.value });
  const list = days.split(/[\s,]+/).filter(Boolean).map(Number), gst = Number(f?.gst_percent ?? 0), part = Math.round(49900 - (49900 * 100) / (100 + gst));
  return <><div className="mb-8 flex flex-wrap items-end justify-between gap-4"><div><h1>Settings</h1><p className="mt-2 max-w-[65ch] text-soft">Only administrators can open this page. Every change is saved in the audit trail.</p></div><LinkButton kind="plain" href="/app/admin/plans">Change prices</LinkButton></div>
    <Load of={s}>{f && <form onSubmit={(e) => { e.preventDefault(); run("save", async () => { load(await api<S>("/admin/settings", { method: "PUT", body: { ...f, gst_percent: gst, grace_days: Number(f.grace_days), reminder_days: list } })); refresh("/admin/settings", "/site"); }, "Settings saved"); }}>
      <Group title="Renewal reminders" lead="Plans don't renew by themselves. Each reminder is an email and a message in the app.">
        <Text label="Days before the plan ends" required={false} value={days} onChange={(e) => setDays(e.target.value)} placeholder="7, 3, 1" inputMode="text" pattern="[0-9,\s]*" hint={list.length ? `${plural(list.length, "reminder")} for each renewal. People can pay from the first one, or 7 days before, whichever is earlier.` : "No reminders before the end. People hear from us only when the plan ends."} />
        <Field label="Reminder message">{(p) => <textarea {...p} required minLength={5} maxLength={300} rows={2} className="field" value={f.reminder_message} onChange={set("reminder_message")} />}</Field>
        <Text label="Grace period in days" type="number" min={0} max={30} required value={f.grace_days} onChange={set("grace_days")} hint="How long people keep access after their plan ends without payment." />
      </Group>
      <Group title="GST" lead="Prices you set already include GST. It is shown at checkout and on receipts.">
        <Text label="GST rate in percent" type="number" min={0} max={40} step="0.01" required value={f.gst_percent} onChange={set("gst_percent")} hint={`In ${rupees(49900)}, ${rupees(part)} is GST. A new rate applies to new payments only.`} />
        <Text label="GSTIN" maxLength={15} value={f.gstin} onChange={set("gstin")} autoCapitalize="characters" hint="Printed on receipts. Leave empty until you're registered." />
      </Group>
      <Group title="Announcements" lead="A line shown at the top of every page, and a switch to pause the assistants.">
        <Text label="Announcement" maxLength={300} value={f.announcement} onChange={set("announcement")} placeholder="New Power BI lessons are here" hint="Leave empty to show nothing." />
        <label className="flex items-start gap-3"><input type="checkbox" className="mt-1 size-5 accent-pen" checked={f.maintenance} onChange={(e) => setF({ ...f, maintenance: e.target.checked })} /><span><b>Pause the assistants for maintenance.</b> Learners can still read chats and lessons. Administrators can still test.</span></label>
        <Field label="Message while paused">{(p) => <textarea {...p} required minLength={5} maxLength={300} rows={2} className="field" value={f.maintenance_message} onChange={set("maintenance_message")} />}</Field>
      </Group>
      <Group title="Invoices" lead="Each payment gets the next number. Inside your state the GST is split into CGST and SGST, and across states it's IGST.">
        <Pick label="Your business's state" value={f.business_state} onChange={set("business_state")}><option value="">Choose a state</option>{STATES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</Pick>
        <div className="grid gap-4 sm:grid-cols-2"><Text label="SAC code" maxLength={8} value={f.sac_code} onChange={set("sac_code")} hint="999293 is commercial training and coaching. Check with your accountant." /><Text label="Invoice number prefix" maxLength={8} pattern="[A-Z0-9\-]{1,8}" value={f.invoice_prefix} onChange={(e) => setF({ ...f, invoice_prefix: e.target.value.toUpperCase() })} hint={`Numbers look like ${f.invoice_prefix || "GA"}/2026-27/00001.`} /></div>
      </Group>
      <Group title="Your business" lead="Shown on receipts, in the footer and on the legal pages.">
        <Text label="Business name" required minLength={2} maxLength={160} value={f.business_name} onChange={set("business_name")} />
        <Field label="Address">{(p) => <textarea {...p} maxLength={400} rows={3} className="field" value={f.business_address} onChange={set("business_address")} />}</Field>
        <Text label="Support email" type="email" value={f.support_email} onChange={set("support_email")} />
        <Field label="Grievance officer" hint="Name and contact details, for the privacy policy.">{(p) => <textarea {...p} maxLength={300} rows={2} className="field" value={f.grievance_officer} onChange={set("grievance_officer")} />}</Field>
        <Field label="Refund policy" hint="Shown in the terms of use.">{(p) => <textarea {...p} maxLength={2000} rows={5} className="field" value={f.refund_policy} onChange={set("refund_policy")} />}</Field>
        {(!f.refund_policy || !f.grievance_officer) && <Notice tone="warn">The {[!f.refund_policy && "refund policy", !f.grievance_officer && "grievance officer"].filter(Boolean).join(" and ")} must be filled in before launch.</Notice>}
      </Group>
      <div className="border-t border-rule py-6"><Button type="submit" busy={busy === "save"}>Save settings</Button></div></form>}</Load>
    <MailSettings /></>;
}
