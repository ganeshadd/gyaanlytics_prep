"use client";
import { dateTime } from "@/lib/api";

export type Thread = { id: string; subject: string; category_name: string; status: "open" | "answered" | "closed"; messages: { from_staff: boolean; body: string; at: string }[]; person?: { id: string; name: string; email: string } | null };
export const statusName = { open: "Waiting for staff", answered: "Answered", closed: "Closed" };

export function Messages({ t, staffName = "Support team", personName = "You" }: { t: Thread; staffName?: string; personName?: string }) {
  return <ol className="space-y-4">{t.messages.map((m, i) => <li key={i} className={`max-w-[68ch] rounded-lg p-4 ${m.from_staff ? "bg-pen-wash" : "border border-rule"}`}><p className="mb-1 text-base text-soft"><b className="text-ink">{m.from_staff ? staffName : personName}</b>, {dateTime(m.at)}</p><p className="whitespace-pre-line [overflow-wrap:anywhere]">{m.body}</p></li>)}</ol>;
}
