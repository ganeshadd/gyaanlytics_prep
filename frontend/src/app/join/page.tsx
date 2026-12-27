"use client";
import { useEffect, useRef, useState } from "react";
import { AuthPage, useLinkToken } from "@/components/auth";
import { LinkButton, Notice, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

type State = { step: "wait" } | { step: "login" } | { step: "done"; name: string; seat: boolean } | { step: "error"; text: string };

export default function Join() {
  const fromLink = useLinkToken(), once = useRef(false);
  const [s, set] = useState<State>({ step: "wait" });
  useEffect(() => {
    if (fromLink === null || once.current) return;
    once.current = true;
    if (fromLink) sessionStorage.setItem("invite", fromLink);
    const token = sessionStorage.getItem("invite");
    if (!token) return set({ step: "error", text: "This link is incomplete. Open it again from your email." });
    api("/invitations/accept", { body: { token } }).then((r) => { sessionStorage.removeItem("invite"); set({ step: "done", name: r.organization, seat: r.has_seat }); },
      (e: ApiError) => { if (e.status === 401) set({ step: "login" }); else { if (e.code === "link_expired") sessionStorage.removeItem("invite"); set({ step: "error", text: e.message }); } });
  }, [fromLink]);
  if (s.step === "wait") return <AuthPage title="Opening your invitation"><Spinner /></AuthPage>;
  if (s.step === "login") return <AuthPage title="You're invited to a workspace" lead="Log in with the email address that received the invitation. If you're new, create an account with that address first, then open the invitation again."><div className="flex flex-wrap gap-3"><LinkButton href="/login">Log in to join</LinkButton><LinkButton href="/register" kind="plain">Create an account</LinkButton></div></AuthPage>;
  if (s.step === "error") return <AuthPage title="We couldn't add you"><div className="mb-6"><Notice tone="bad">{s.text}</Notice></div><LinkButton href="/app" kind="plain">Go to your assistants</LinkButton></AuthPage>;
  return <AuthPage title={`You've joined ${s.name}`}><p className="mb-6 max-w-[55ch] text-soft">{s.seat ? "" : "No seat is free yet. Ask your admin for one to use the workspace's assistants. "}Trainers can see your activity, your check scores and the topics you finish. They can't read your chats.</p><LinkButton href="/app">See your assistants</LinkButton></AuthPage>;
}
