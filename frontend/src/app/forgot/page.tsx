"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AuthPage } from "@/components/auth";
import { Button, Notice, Text } from "@/components/ui";
import { api } from "@/lib/api";

export default function Forgot() {
  const [email, setEmail] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false), [done, setDone] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await api("/auth/forgot-password", { body: { email } }); setDone(true); } catch (x) { setError((x as Error).message); }
    setBusy(false);
  }
  if (done) return <AuthPage title="Check your email" lead={<>If <b className="text-ink">{email}</b> has an account, a link is on its way. It works for one hour.</>}><Link href="/login" className="text-pen underline underline-offset-4">Back to log in</Link></AuthPage>;
  return <AuthPage title="Reset your password" lead="We'll email you a link to choose a new one."><form onSubmit={submit} className="space-y-5">{error && <Notice tone="bad">{error}</Notice>}<Text label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /><Button type="submit" busy={busy}>Send the link</Button></form></AuthPage>;
}
