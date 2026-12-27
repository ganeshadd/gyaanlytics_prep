"use client";
import { useEffect, useRef, useState } from "react";
import { AuthPage, useLinkToken } from "@/components/auth";
import { LinkButton, Notice, Spinner } from "@/components/ui";
import { api } from "@/lib/api";

export default function Verify() {
  const token = useLinkToken(), once = useRef(false);
  const [state, set] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (token === null || once.current) return;
    once.current = true;
    api("/auth/verify-email", { body: { token } }).then(() => set({ ok: true, text: "You can log in now." }), (e) => set({ ok: false, text: e.message }));
  }, [token]);
  if (!state) return <AuthPage title="Confirming your email"><Spinner /></AuthPage>;
  return <AuthPage title={state.ok ? "Email confirmed" : "This link didn't work"}>{state.ok ? <p className="mb-6 text-soft">{state.text}</p> : <div className="mb-6"><Notice tone="bad">{state.text}</Notice></div>}<LinkButton href="/login">Log in</LinkButton></AuthPage>;
}
