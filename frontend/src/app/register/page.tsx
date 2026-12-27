"use client";
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { AuthPage } from "@/components/auth";
import { Button, Notice, Pick, Text } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function Register() {
  const [f, setF] = useState({ name: "", email: "", password: "", mobile: "", account_type: "learner", accept_terms: false });
  const [error, setError] = useState<ApiError | null>(null), [busy, setBusy] = useState(false), [done, setDone] = useState(false);
  useEffect(() => { if (new URLSearchParams(window.location.search).get("type") === "institution") setF((x) => ({ ...x, account_type: "institution" })); }, []);
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await api("/auth/register", { body: { ...f, mobile: f.mobile || null } }); setDone(true); } catch (x) { setError(x as ApiError); }
    setBusy(false);
  }
  if (done) return <AuthPage title="Check your email" lead={<>We sent a link to <b className="text-ink">{f.email}</b>. Open it to confirm your address, then log in.</>}><p className="text-soft">No email after a few minutes? Look in your spam folder, or <Link href="/login" className="text-pen underline underline-offset-4">log in</Link> to send it again.</p></AuthPage>;
  const weak = error?.code === "weak_password";
  return (
    <AuthPage title="Create a free account" lead="Two assistants and 100 credits a month. No card needed." after={<>Already have an account? <Link href="/login" className="font-semibold text-pen underline underline-offset-4">Log in</Link></>}>
      <form onSubmit={submit} className="space-y-5">
        {error && !weak && <Notice tone="bad">{error.message}</Notice>}
        <Text label="Name" autoComplete="name" required maxLength={120} value={f.name} onChange={set("name")} />
        <Text label="Email" type="email" autoComplete="email" required value={f.email} onChange={set("email")} />
        <Text label="Password" type="password" autoComplete="new-password" required minLength={10} value={f.password} onChange={set("password")} error={weak ? error!.message : null} hint="At least 10 characters. Three unrelated words work well." />
        <Text label="Mobile number (optional)" type="tel" autoComplete="tel" value={f.mobile} onChange={set("mobile")} />
        <Pick label="I'm joining as" value={f.account_type} onChange={set("account_type")}><option value="learner">A learner</option><option value="professional">A working professional</option><option value="trainer">A trainer</option><option value="institution">A college or institution</option></Pick>
        <label className="flex items-start gap-3"><input type="checkbox" required checked={f.accept_terms} onChange={(e) => setF({ ...f, accept_terms: e.target.checked })} className="mt-1 size-5 shrink-0 accent-pen" /><span>I agree to the <Link href="/terms" target="_blank" className="text-pen underline underline-offset-4">terms</Link> and <Link href="/privacy" target="_blank" className="text-pen underline underline-offset-4">privacy policy</Link>.</span></label>
        <Button type="submit" busy={busy}>Create account</Button>
      </form>
    </AuthPage>
  );
}
