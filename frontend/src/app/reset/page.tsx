"use client";
import { useState, type FormEvent } from "react";
import { AuthPage, useLinkToken } from "@/components/auth";
import { Button, LinkButton, Notice, Text } from "@/components/ui";
import { api } from "@/lib/api";

export default function Reset() {
  const token = useLinkToken();
  const [password, setPassword] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false), [done, setDone] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await api("/auth/reset-password", { body: { token, password } }); setDone(true); } catch (x) { setError((x as Error).message); }
    setBusy(false);
  }
  if (done) return <AuthPage title="Password changed" lead="You were logged out on every device."><LinkButton href="/login">Log in</LinkButton></AuthPage>;
  return <AuthPage title="Choose a new password"><form onSubmit={submit} className="space-y-5">{error && <Notice tone="bad">{error}</Notice>}<Text label="New password" type="password" autoComplete="new-password" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} hint="At least 10 characters. Three unrelated words work well." /><Button type="submit" busy={busy} disabled={token === null}>Change password</Button></form></AuthPage>;
}
