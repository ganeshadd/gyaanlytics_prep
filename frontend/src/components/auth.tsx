"use client";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { Logo } from "./book";

export function AuthPage({ title, lead, children, after }: { title: string; lead?: ReactNode; children: ReactNode; after?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-desk px-4 py-8 sm:py-14">
      <main className="relative mx-auto max-w-xl rounded-sm border border-edge bg-page py-9 pr-6 pl-12 sm:pr-10 sm:pl-20">
        <span aria-hidden className="absolute inset-y-0 left-7 w-px bg-margin sm:left-12" />
        <Link href="/" className="mb-9 inline-block" aria-label="Gyaanlytics AI home"><Logo /></Link>
        <h1>{title}</h1>{lead && <p className="mt-2 text-soft">{lead}</p>}
        <div className="mt-6">{children}</div>{after && <div className="mt-7 text-soft">{after}</div>}
      </main>
    </div>
  );
}

/** Tokens travel after the #, which browsers never send to a server, and are removed from the address bar. */
export function useLinkToken() {
  const [token, set] = useState<string | null>(null);
  useEffect(() => {
    const t = window.location.hash.slice(1);
    set(t);
    if (t) window.history.replaceState(null, "", window.location.pathname);
  }, []);
  return token;
}

export const safeNext = (next: string | null) => (next && /^\/(app|join)(\/|$|\?)/.test(next) ? next : "/app");
