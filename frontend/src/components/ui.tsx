"use client";
import { X } from "lucide-react";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { ApiError } from "@/lib/api";

const base = "inline-flex items-center justify-center gap-2 rounded-md font-semibold whitespace-nowrap transition-colors disabled:opacity-55 [&_svg]:size-[1.15em] [&_svg]:shrink-0";
const kinds = {
  main: "bg-pen text-pen-ink hover:brightness-110",
  plain: "border border-edge bg-page text-ink hover:bg-desk",
  quiet: "text-ink hover:bg-desk",
  danger: "border border-wrong text-wrong bg-page hover:bg-wrong-wash",
};
const sizes = { md: "min-h-11 px-4", sm: "min-h-9 px-3 text-base", icon: "size-10" };
type Look = { kind?: keyof typeof kinds; size?: keyof typeof sizes };
const look = ({ kind = "main", size = "md" }: Look, extra = "") => `${base} ${kinds[kind]} ${sizes[size]} ${extra}`;

export function Button({ kind, size, busy, className, children, ...rest }: ComponentProps<"button"> & Look & { busy?: boolean }) {
  return <button type="button" {...rest} disabled={rest.disabled || busy} aria-busy={busy || undefined} className={look({ kind, size }, className)}>{busy && <Spinner />}{children}</button>;
}
/** A plain link that looks like a button, for files and other non-page addresses. */
export function FileButton({ kind, size, className, ...rest }: ComponentProps<"a"> & Look) {
  return <a {...rest} className={look({ kind, size }, className)} />;
}
export function LinkButton({ kind, size, className, ...rest }: ComponentProps<typeof Link> & Look) {
  return <Link {...rest} className={look({ kind, size }, className)} />;
}
export const Spinner = () => <span aria-hidden className="size-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent" />;

export function Field({ label, hint, error, children, className }: { label: string; hint?: ReactNode; error?: string | null; className?: string; children: (p: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode }) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-semibold">{label}</label>
      {children({ id, "aria-describedby": hint || error ? `${id}-note` : undefined, "aria-invalid": !!error || undefined })}
      {(error || hint) && <p id={`${id}-note`} className={`mt-1 text-base ${error ? "text-wrong" : "text-soft"}`}>{error || hint}</p>}
    </div>
  );
}
export function Text({ label, hint, error, wrap, ...rest }: ComponentProps<"input"> & { label: string; hint?: ReactNode; error?: string | null; wrap?: string }) {
  return <Field label={label} hint={hint} error={error} className={wrap}>{(p) => <input {...p} {...rest} className={`field ${rest.className ?? ""}`} />}</Field>;
}
export function Pick({ label, hint, wrap, children, ...rest }: ComponentProps<"select"> & { label: string; hint?: ReactNode; wrap?: string }) {
  return <Field label={label} hint={hint} className={wrap}>{(p) => <select {...p} {...rest} className="field">{children}</select>}</Field>;
}

export function Notice({ tone = "info", children, action }: { tone?: "info" | "bad" | "good" | "warn"; children: ReactNode; action?: ReactNode }) {
  const c = { info: "bg-pen-wash text-ink", bad: "bg-wrong-wash text-wrong", good: "bg-tick-wash text-tick", warn: "bg-warn-wash text-warn" }[tone];
  return <div role={tone === "bad" ? "alert" : "status"} className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-md px-4 py-3 ${c}`}><div className="max-w-[70ch]">{children}</div>{action}</div>;
}

export function Dialog({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (open && d && !d.open) d.showModal();
    if (!open && d?.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      className={`m-auto w-[calc(100vw-2rem)] ${wide ? "max-w-3xl" : "max-w-lg"} rounded-lg border border-edge bg-page p-0 text-ink`}>
      {open && <div className="p-5 sm:p-7">
        <div className="mb-4 flex items-start justify-between gap-4"><h2 id={id}>{title}</h2>
          <Button kind="quiet" size="icon" aria-label="Close" onClick={onClose} className="-mt-2 -mr-2"><X /></Button></div>
        {children}
      </div>}
    </dialog>
  );
}

type Toast = { id: number; text: string; bad?: boolean };
const ToastContext = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastContext);
export function Toasts({ children }: { children: ReactNode }) {
  const [list, set] = useState<Toast[]>([]);
  const push = useCallback((text: string, bad?: boolean) => {
    const id = Date.now() + Math.random();
    set((l) => [...l.slice(-2), { id, text, bad }]);
    setTimeout(() => set((l) => l.filter((t) => t.id !== id)), bad ? 7000 : 4000);
  }, []);
  return (
    <ToastContext value={push}>
      {children}
      <div aria-live="polite" className="no-print pointer-events-none fixed inset-x-0 bottom-20 z-50 flex flex-col items-center gap-2 px-4 md:top-14 md:bottom-auto md:items-end md:px-8">
        {list.map((t) => <div key={t.id} className={`rounded-md px-4 py-2.5 font-semibold ${t.bad ? "bg-wrong text-page" : "bg-ink text-page"}`}>{t.text}</div>)}
      </div>
    </ToastContext>
  );
}

/** Runs an action, keeps track of "busy", and shows what went wrong. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (name: string, work: () => Promise<unknown>, done?: string) => {
    setBusy(name);
    try { await work(); if (done) toast(done); return true; }
    catch (e) { toast(e instanceof ApiError ? e.message : "Something went wrong. Try again.", true); return false; }
    finally { setBusy(null); }
  };
  return { busy, run };
}

export function Page({ title, lead, action, children, wide }: { title: string; lead?: ReactNode; action?: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <div className={`mx-auto px-4 py-7 sm:px-8 sm:py-10 ${wide ? "max-w-7xl" : "max-w-5xl"}`}>
      <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div><h1>{title}</h1>{lead && <p className="mt-2 max-w-[62ch] text-soft">{lead}</p>}</div>{action}
      </header>
      {children}
    </div>
  );
}
export function Load({ of: { error, data, mutate }, children }: { of: { error?: ApiError; data?: any; mutate: () => void }; children: ReactNode }) {
  if (data) return children;
  if (error) return <Notice tone="bad" action={<Button kind="plain" size="sm" onClick={() => mutate()}>Try again</Button>}>{error.message}</Notice>;
  return <div role="status" className="flex items-center gap-3 py-10 text-soft"><Spinner />Loading</div>;
}
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="ruled rounded-lg border border-rule px-6 pt-8 pb-8"><p className="font-semibold">{title}</p>{children && <p className="max-w-[60ch] text-soft">{children}</p>}{action && <div className="mt-4">{action}</div>}</div>;
}
export function Tag({ tone = "plain", children }: { tone?: "plain" | "good" | "bad" | "warn" | "pen"; children: ReactNode }) {
  const c = { plain: "bg-desk text-soft", good: "bg-tick-wash text-tick", bad: "bg-wrong-wash text-wrong", warn: "bg-warn-wash text-warn", pen: "bg-pen-wash text-pen" }[tone];
  return <span className={`inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[0.9375rem] leading-snug font-medium whitespace-nowrap ${c}`}>{children}</span>;
}
export function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  const p = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return <div role="meter" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max} className="h-2 overflow-hidden rounded-full bg-rule"><div className={`h-full rounded-full ${p <= 20 ? "bg-wrong" : "bg-pen"}`} style={{ width: `${p}%` }} /></div>;
}
export function Tabs<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string }) {
  return <div role="group" aria-label={label} className="inline-flex max-w-full overflow-x-auto rounded-md border border-edge">{options.map(([v, text]) =>
    <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)} className={`min-h-10 px-4 font-semibold whitespace-nowrap not-first:border-l not-first:border-edge ${v === value ? "bg-pen text-pen-ink" : "hover:bg-desk"}`}>{text}</button>)}</div>;
}

// ---------- charts: one series, one colour, a tooltip, and a table underneath ----------
export function DayBars({ data, name }: { data: { day: string; value: number }[]; name: string }) {
  const [at, setAt] = useState<number | null>(null);
  const max = Math.max(1, ...data.map((d) => d.value));
  const label = (d: string) => new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(new Date(d));
  return (
    <figure>
      <div className="relative flex h-44 items-end gap-0.5 border-b border-edge pt-8" onPointerLeave={() => setAt(null)}>
        <span className="absolute top-0 left-0 text-[0.9375rem] text-soft" aria-hidden>{at === null ? `Highest day: ${num2(max)}` : `${label(data[at].day)}: ${num2(data[at].value)} ${name}`}</span>
        {data.map((d, i) => <div key={d.day} onPointerEnter={() => setAt(i)} className="flex h-full min-w-0 flex-1 items-end"><div className={`mx-auto w-full max-w-6 rounded-t-[4px] bg-pen ${at !== null && at !== i ? "opacity-45" : ""}`} style={{ height: d.value ? `max(3px, ${(d.value / max) * 100}%)` : 0 }} /></div>)}
      </div>
      <div className="mt-1 flex justify-between text-[0.9375rem] text-soft" aria-hidden><span>{label(data[0].day)}</span><span>{label(data[data.length - 1].day)}</span></div>
      <details className="mt-2 text-base"><summary className="text-soft">Show as a table</summary>
        <table className="mt-2 w-full max-w-xs"><thead><tr className="text-left"><th>Day</th><th className="text-right capitalize">{name}</th></tr></thead><tbody>{data.filter((d) => d.value).map((d) => <tr key={d.day} className="border-t border-rule"><td className="py-1">{label(d.day)}</td><td className="text-right tabular-nums">{num2(d.value)}</td></tr>)}</tbody></table></details>
    </figure>
  );
}
const num2 = (n: number) => new Intl.NumberFormat("en-IN").format(n);
export function fillDays(rows: { day: string; value: number }[], days: number) {
  const map = new Map(rows.map((r) => [r.day, r.value]));
  return Array.from({ length: days }, (_, i) => {
    const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(Date.now() - (days - 1 - i) * 86400000);
    return { day, value: map.get(day) ?? 0 };
  });
}
export function RankBars({ rows, unit }: { rows: { name: string; value: number }[]; unit: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <p className="text-soft">Nothing yet.</p>;
  return <ul className="space-y-3">{rows.map((r) => <li key={r.name} title={`${r.name}: ${num2(r.value)} ${unit}`}><div className="flex justify-between gap-4"><span className="truncate">{r.name}</span><span className="tabular-nums">{num2(r.value)} <span className="text-soft">{unit}</span></span></div><div className="mt-1 h-2 rounded-r-[4px] bg-pen" style={{ width: `max(3px, ${(r.value / max) * 100}%)` }} /></li>)}</ul>;
}
export const Table = ({ head, children, label }: { head: string[]; children: ReactNode; label: string }) => (
  <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={label}><table className="w-full min-w-[42rem] text-left [&_td]:py-3 [&_td]:pr-4 [&_th]:pr-4 [&_tbody_tr]:border-t [&_tbody_tr]:border-rule"><thead><tr>{head.map((h, i) => <th key={i} className="pb-2 font-semibold">{h || <span className="sr-only">Actions</span>}</th>)}</tr></thead><tbody>{children}</tbody></table></div>
);
