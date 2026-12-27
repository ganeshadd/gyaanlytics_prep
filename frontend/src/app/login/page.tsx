"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AuthPage, safeNext } from "@/components/auth";
import { Button, Notice, Text } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function Login() {
  const [email, setEmail] = useState(""), [password, setPassword] = useState(""), [code, setCode] = useState("");
  const [step, setStep] = useState<"password" | "code">("password");
  const [error, setError] = useState<ApiError | null>(null), [busy, setBusy] = useState(false), [sent, setSent] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api("/auth/login", { body: { email, password, ...(step === "code" ? { code } : {}) } });
      const pending = sessionStorage.getItem("invite");
      window.location.assign(pending ? "/join" : safeNext(new URLSearchParams(window.location.search).get("next")));
    } catch (x) {
      const err = x as ApiError;
      if (err.code === "code_required") setStep("code"); else setError(err);
      setBusy(false);
    }
  }
  return (
    <AuthPage title={step === "code" ? "Enter your code" : "Log in"} lead={step === "code" ? "Open your authenticator app and type the 6-digit code for Gyaanlytics AI." : undefined}
      after={step === "password" && <>New here? <Link href="/register" className="font-semibold text-pen underline underline-offset-4">Create a free account</Link></>}>
      <form onSubmit={submit} className="space-y-5">
        {error && <Notice tone="bad" action={error.code === "unverified" && !sent ? <Button kind="plain" size="sm" onClick={async () => { await api("/auth/resend-verification", { body: { email } }); setSent(true); }}>Send the link again</Button> : undefined}>{sent ? "Link sent. Check your email." : error.message}</Notice>}
        {step === "password" ? <>
          <Text label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          <Text label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} hint={<Link href="/forgot" className="text-pen underline underline-offset-4">Forgot your password?</Link>} />
        </> : <Text label="6-digit code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" required autoFocus value={code} onChange={(e) => setCode(e.target.value.replace(/\s/g, ""))} className="text-2xl tracking-widest" />}
        <Button type="submit" busy={busy}>Log in</Button>
      </form>
    </AuthPage>
  );
}
