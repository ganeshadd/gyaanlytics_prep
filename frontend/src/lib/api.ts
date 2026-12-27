import useSWR, { mutate } from "swr";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

async function read(res: Response) {
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    throw new ApiError(res.status, body?.error?.code ?? "unknown", body?.error?.message ?? "The server didn't respond. Check your connection and try again.");
  }
  return body;
}

export async function api<T = any>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const form = options.body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: options.method ?? (options.body ? "POST" : "GET"),
      headers: { "X-Gyaan": "web", ...(options.body && !form ? { "Content-Type": "application/json" } : {}) },
      body: form ? (options.body as FormData) : options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "offline", "You seem to be offline. Check your connection and try again.");
  }
  return read(res);
}

export function useApi<T = any>(path: string | null, options: { refreshInterval?: number | ((d?: T) => number) } = {}) {
  return useSWR<T, ApiError>(path, (p: string) => api<T>(p), {
    revalidateOnFocus: false, refreshInterval: options.refreshInterval as any,
    shouldRetryOnError: (e: unknown) => !(e instanceof ApiError) || e.status === 0 || e.status >= 500,
  });
}

export const refresh = (...paths: string[]) => Promise.all(paths.map((p) => mutate((key) => typeof key === "string" && key.startsWith(p))));

type Handlers = Record<string, (data: any) => void>;

/** Reads the reply stream. Aborting the signal stops the reply on the server too. */
export async function streamChat(body: unknown, on: Handlers, signal: AbortSignal) {
  const res = await fetch("/api/chat/completions", { method: "POST", headers: { "X-Gyaan": "web", "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!res.ok || !res.body) return read(res);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", ended = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const kind = /^event: (.+)$/m.exec(block)?.[1], data = /^data: (.+)$/m.exec(block)?.[1];
      if (!kind || !data) continue;
      if (kind === "done" || kind === "error") ended = true;
      on[kind]?.(JSON.parse(data));
    }
  }
  if (!ended) throw new ApiError(0, "cut_off", "The connection dropped. Your reply may still be saved. Reload the page to check.");
}

// ---------- formatting ----------
export const rupees = (paise: number) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: paise % 100 ? 2 : 0 }).format(paise / 100);
export const num = (n: number) => new Intl.NumberFormat("en-IN").format(n);
export const date = (d: string | Date) => new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(d));
export const dateTime = (d: string) => new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(d));
export const bytes = (n: number) => (n >= 1048576 ? `${(n / 1048576).toFixed(n >= 10485760 ? 0 : 1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
export const plural = (n: number, one: string, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;
export const seconds = (ms: number) => `${(ms / 1000).toFixed(ms < 9950 ? 1 : 0)} s`;

// ---------- shapes ----------
export type Cover = "indigo" | "marigold" | "bottle" | "teal" | "brick" | "plum" | "slate" | "rose";
export type Assistant = { id: string; slug: string; name: string; subject: string; description: string; audience: string; features: string[]; starters: string[]; cover: Cover; min_tier: number; available: boolean; allowed: boolean; from_workspace: boolean };
export type Source = { n: number; document: string; location: string; excerpt: string };
export type Message = { id: string; role: "user" | "assistant"; content: string; sources: Source[]; status: string; credits: number; duration_ms: number; feedback: "up" | "down" | null };
/** How long a plan lasts. state: free (no end), active, renew_soon (7 days or less), ending (won't renew), grace (ended, renew to keep access). */
export type Validity = { state: "free" | "active" | "renew_soon" | "ending" | "grace"; valid_until: string | null; days_left: number | null; grace_until: string | null; refill_at: string; source: string };
export type Me = { id: string; name: string; email: string; mobile: string | null; account_type: string; is_platform_admin: boolean; admin_role: "owner" | "finance" | "support" | null; admin_perms: string[]; admin_ready: boolean; two_step: boolean; plan: ({ code: string; name: string; status: string } & Validity) | null; credits: { balance: number; allowance: number; refill_at: string | null }; organizations: { id: string; name: string; kind: string; role: string; has_seat: boolean; active: boolean; plan: ({ name: string } & Validity) | null }[]; unread: number; demo_engine: boolean; sandbox_payments: boolean };
export type Plan = { id?: string; code: string; name: string; tagline: string; audience: "b2c" | "b2b"; price_paise: number; list_price_paise: number; period_months: number; tier: number; monthly_credits: number; max_documents: number; storage_mb: number; seats: number; assistants: string[]; is_active?: boolean; subscribers?: number };
export type Doc = { id: string; filename: string; kind: string; size_bytes: number; status: "queued" | "processing" | "ready" | "failed"; error: string | null; pages: number; collection_id: string | null; organization_id: string | null; created_at: string };
export type Site = { business_name: string; business_address: string; support_email: string; grievance_officer: string; refund_policy: string; gstin: string; gst_percent: number; grace_days: number; reminder_days: number[]; announcement: string; maintenance: boolean; maintenance_message: string; ai?: { hosted: { name: string; note: string }[] } };
export type Offer = { code: string; description: string; plan_codes: string[]; audience: "any" | "b2c" | "b2b"; ends_at: string | null };
export const useSite = () => useApi<Site>("/site");
export const useMe = () => useApi<Me>("/users/me");
