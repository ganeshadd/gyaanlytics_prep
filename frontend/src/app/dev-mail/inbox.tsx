"use client";
import { Empty, Load, Page } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function Inbox() {
  const box = useApi<{ to: string; subject: string; body: string; link: string }[]>("/dev/mailbox", { refreshInterval: 3000 });
  return <Page title="Development mailbox" lead="Emails this copy of the app would have sent. This page doesn't exist in production."><Load of={box}>{box.data?.length ? <ul className="divide-y divide-rule border-y border-edge">{box.data.map((m, i) => <li key={i} className="py-5"><p className="font-semibold">{m.subject}</p><p className="text-soft">To {m.to}</p><p className="mt-2 whitespace-pre-line">{m.body}</p>{m.link && <a href={m.link} className="break-all text-pen underline">{m.link}</a>}</li>)}</ul> : <Empty title="No emails yet">Register an account and its confirmation link appears here.</Empty>}</Load></Page>;
}
