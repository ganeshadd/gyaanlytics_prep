import type { ReactNode } from "react";
import { SiteFooter, SiteHeader } from "./site";
import { Notice } from "./ui";

export function Legal({ title, children }: { title: string; children: ReactNode }) {
  return <><SiteHeader /><main className="mx-auto max-w-3xl px-4 py-10 sm:px-8"><h1 className="mb-6">{title}</h1><Notice tone="warn">Draft for legal review. It describes what the software does today. Have a lawyer check it before launch.</Notice><div className="prose mt-8">{children}</div></main><SiteFooter /></>;
}
