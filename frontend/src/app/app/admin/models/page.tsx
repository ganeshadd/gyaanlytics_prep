"use client";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Button, Dialog, Load, Notice, Pick, Table, Tag, Text, useAction } from "@/components/ui";
import { api, ApiError, num, useApi, useMe } from "@/lib/api";

type Preset = { key: string; name: string; kind: "openai" | "ollama"; base_url: string; site: string; role: string; chat_model: string; price_in: number; price_out: number; embed_model: string; extra: object; privacy_note: string; about: string };
type Prov = { id: string; name: string; kind: "openai" | "ollama"; base_url: string; key: string; extra: object; privacy_note: string; is_enabled: boolean; models: number };
type M = { id: string; name: string; label: string; provider_id: string | null; provider: string; api_model: string; context_limit: number; credits_per_1k_input: number; credits_per_1k_output: number; price_input_usd: number; price_output_usd: number; is_enabled: boolean; is_default: boolean; fallback_order: number; installed: boolean; problem: string; month: { replies: number; input_tokens: number; output_tokens: number; cost_usd: number } };
type Search = { provider_id: string | null; model: string; local_model: string; waiting: number; engine: string };
type Result = { chat: null | { ok: boolean; model: string; ms?: number; reply?: string; input_tokens?: number | null; output_tokens?: number | null; thinking?: boolean; error?: string }; search: null | { ok: boolean; model: string; size?: number; error?: string } };

const usd = (n: number) => n < 0.01 && n > 0 ? "under $0.01" : `$${n.toFixed(2)}`;
const tokens = (n: number) => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n);

function TestResult({ r, name }: { r: Result; name: string }) {
  const c = r.chat, s = r.search;
  return <div className="mt-4 grid gap-2">
    {c && (c.ok ? <Notice tone="good">{name} answered in {num(c.ms ?? 0)} ms with “{c.reply}”. It read {c.input_tokens ?? "?"} tokens and wrote {c.output_tokens ?? "?"}.{c.thinking && " It also spent tokens thinking. Add the setting that turns thinking off under Advanced."}</Notice> : <Notice tone="bad">{c.model}: {c.error}</Notice>)}
    {s && (s.ok ? <Notice tone="good">Document search works with {s.model}: each passage becomes {s.size} numbers.</Notice> : <Notice tone="bad">{s.model}: {s.error}</Notice>)}
  </div>;
}

type Form = { id: string; preset: Preset | null; name: string; kind: "openai" | "ollama"; base_url: string; api_key: string; extra: string; privacy_note: string; is_enabled: boolean; add: boolean; api_model: string; label: string; price_in: number; price_out: number; search: boolean; embed_model: string; hasKey: string };

function Providers({ presets, provs, reload, search }: { presets: Preset[]; provs: Prov[]; reload: () => Promise<unknown>; search: Search | undefined }) {
  const { busy, run } = useAction(), [f, setF] = useState<Form | null>(null), [results, setResults] = useState<Record<string, Result>>({}), [advanced, setAdvanced] = useState(false);
  const start = (p: Preset) => { setAdvanced(p.key === "custom" || p.key === "ollama"); setF({ id: "new", preset: p, name: p.name, kind: p.kind, base_url: p.base_url, api_key: "", extra: JSON.stringify(p.extra, null, 2), privacy_note: p.privacy_note, is_enabled: true, add: !!p.chat_model, api_model: p.chat_model, label: p.chat_model ? `Qwen 3.5 9B (${p.name})` : "", price_in: p.price_in, price_out: p.price_out, search: !!p.embed_model && !search?.provider_id, embed_model: p.embed_model, hasKey: "" }); };
  const edit = (p: Prov) => { setAdvanced(true); setF({ id: p.id, preset: null, name: p.name, kind: p.kind, base_url: p.base_url, api_key: "", extra: JSON.stringify(p.extra, null, 2), privacy_note: p.privacy_note, is_enabled: p.is_enabled, add: false, api_model: "", label: "", price_in: 0, price_out: 0, search: false, embed_model: "", hasKey: p.key }); };
  const test = (id: string, embed = "") => run(`t${id}`, async () => { const r = await api<Result>(`/admin/providers/${id}/test`, { method: "POST", body: { embed_model: embed } }); setResults((x) => ({ ...x, [id]: r })); await reload(); });
  const save = async () => {
    let extra = {};
    try { extra = f!.extra.trim() ? JSON.parse(f!.extra) : {}; } catch { throw new ApiError(422, "json", "The extra settings aren't valid JSON. Check the brackets and quotes."); }
    const body = { name: f!.name, kind: f!.kind, base_url: f!.base_url, api_key: f!.api_key, extra, privacy_note: f!.privacy_note, is_enabled: f!.is_enabled,
      add_model: f!.add ? { api_model: f!.api_model, label: f!.label, price_input_usd: f!.price_in, price_output_usd: f!.price_out } : null, use_for_search: f!.search ? f!.embed_model : null };
    const r = await api<{ id: string; reindexing: number }>(`/admin/providers/${f!.id}`, { method: "PUT", body });
    const embed = f!.search ? f!.embed_model : "";
    setF(null); await reload(); await test(r.id, embed);
  };
  const have = new Set(provs.map((p) => p.name.toLowerCase()));
  const recommended = presets.filter((p) => ["deepinfra", "together"].includes(p.key) && !have.has(p.name.toLowerCase())), other = presets.filter((p) => !["deepinfra", "together"].includes(p.key) && !have.has(p.name.toLowerCase()));
  return <section className="mb-12">
    <h2>Where replies come from</h2>
    <p className="mb-5 mt-1 max-w-[70ch] text-soft">Hosted providers run the model for you and charge for what you use, so there's no GPU to rent. Connect a main provider and a backup. If one is down or busy, replies move to the next model in the list.</p>
    {provs.length > 0 && <ul className="mb-6 grid gap-3">{provs.map((p) => <li key={p.id} className="rounded-lg bg-desk p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-lg font-semibold">{p.name} {!p.is_enabled && <Tag>Off</Tag>}</p><p className="text-soft">{p.kind === "ollama" ? "Ollama server" : "Hosted"}, {p.models === 1 ? "1 model" : `${p.models} models`}{p.key && `, key ${p.key}`}</p><p className="code text-soft">{p.base_url}</p></div>
        <div className="flex flex-wrap gap-2"><Button kind="plain" size="sm" busy={busy === `t${p.id}`} onClick={() => test(p.id, search?.provider_id === p.id ? search.model : "")}>Test</Button><Button kind="plain" size="sm" onClick={() => edit(p)}>Edit</Button><Button kind="plain" size="sm" onClick={() => { if (confirm(`Remove ${p.name}?`)) run(`d${p.id}`, async () => { await api(`/admin/providers/${p.id}`, { method: "DELETE" }); await reload(); }, "Provider removed"); }}>Remove</Button></div></div>
      {results[p.id] && <TestResult r={results[p.id]} name={p.name} />}
    </li>)}</ul>}
    {recommended.length > 0 && <div className="grid gap-3 sm:grid-cols-2">{recommended.map((p) => <button key={p.key} type="button" onClick={() => start(p)} className="rounded-lg border-2 border-rule p-4 text-left hover:border-pen focus-visible:border-pen">
      <p className="flex flex-wrap items-center gap-2 text-lg font-semibold"><Plus className="size-5" />Connect {p.name} <Tag tone="pen">{p.role}</Tag></p><p className="mt-1 text-soft">{p.about}</p><p className="mt-2 text-sm">Qwen 3.5 9B at ${p.price_in.toFixed(2)} per million tokens read and ${p.price_out.toFixed(2)} per million written.</p></button>)}</div>}
    <p className="mt-4 text-soft">{recommended.length ? "Or connect" : "Connect"} {other.map((p, i) => <span key={p.key}>{i > 0 && (i === other.length - 1 ? " or " : ", ")}<button type="button" className="text-pen underline underline-offset-4" onClick={() => start(p)}>{p.key === "custom" ? "another service" : p.name}</button></span>)}.</p>

    <Dialog open={!!f} onClose={() => setF(null)} title={f?.id === "new" ? `Connect ${f?.preset?.name || "a service"}` : `Edit ${f?.name}`} wide>{f && <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); run("save", save, f.id === "new" ? `${f.name} connected` : "Provider saved"); }}>
      {f.preset?.site && <ol className="list-decimal space-y-1 pl-5"><li>Create an account at <a className="text-pen underline underline-offset-4" href={f.preset.site} target="_blank" rel="noreferrer">{f.preset.site.replace("https://", "")}</a> and add a little credit.</li><li>Create an API key in its dashboard and paste it below.</li>{f.preset.key === "together" && <li>In Organization settings, under Privacy, check that zero data retention is on.</li>}</ol>}
      <div className="grid gap-4 sm:grid-cols-2">
        {(f.id !== "new" || !f.preset?.name) && <Text label="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}
        <Text label="API key" type="password" autoComplete="off" required={f.kind === "openai" && !f.hasKey} value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} placeholder={f.hasKey ? `Saved, ${f.hasKey}. Type to replace` : f.kind === "ollama" ? "Only if the server needs a token" : ""} hint="Stored encrypted. It's never shown again." />
      </div>
      {f.id === "new" && f.preset?.chat_model !== "" && <fieldset className="grid gap-3 rounded-md bg-desk p-4"><label className="flex items-center gap-3 font-semibold"><input type="checkbox" className="size-5 accent-pen" checked={f.add} onChange={(e) => setF({ ...f, add: e.target.checked })} />Add a model from {f.name || "this provider"} to the list</label>
        {f.add && <div className="grid gap-4 sm:grid-cols-2"><Text label="Provider's name for the model" required value={f.api_model} onChange={(e) => setF({ ...f, api_model: e.target.value.trim() })} /><Text label="Name to show" required value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
          {f.kind === "openai" && <><Text label="Price per million tokens read, US$" type="number" min={0} step="0.01" value={f.price_in} onChange={(e) => setF({ ...f, price_in: Number(e.target.value) })} /><Text label="Price per million tokens written, US$" type="number" min={0} step="0.01" value={f.price_out} onChange={(e) => setF({ ...f, price_out: Number(e.target.value) })} hint="Only used to estimate your monthly bill." /></>}</div>}</fieldset>}
      {f.id === "new" && f.preset?.embed_model && <label className="flex items-start gap-3"><input type="checkbox" className="mt-1 size-5 accent-pen" checked={f.search} onChange={(e) => setF({ ...f, search: e.target.checked })} /><span>Also use {f.name} for document search, with {f.embed_model}<span className="block text-soft">Uploaded documents are read again, which takes a few minutes.</span></span></label>}
      <button type="button" className="justify-self-start text-pen underline underline-offset-4" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>{advanced ? "Hide advanced settings" : "Advanced settings"}</button>
      {advanced && <div className="grid gap-4 sm:grid-cols-2">
        <Pick label="Type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Form["kind"] })}><option value="openai">OpenAI-style API</option><option value="ollama">Ollama server</option></Pick>
        <Text label="Address" required value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} hint={f.kind === "openai" ? "Must start with https://" : "Keep this server's port closed to everyone except this app."} />
        {f.kind === "openai" && <Field2 label="Extra settings sent with every reply, as JSON" value={f.extra} onChange={(v) => setF({ ...f, extra: v })} />}
        {f.kind === "openai" && <Text wrap="sm:col-span-2" label="What it does with questions, for your privacy page" value={f.privacy_note} onChange={(e) => setF({ ...f, privacy_note: e.target.value })} hint={`Shown as: “${f.name || "The provider"} ${f.privacy_note || "..."}.” Check it against the provider's own policy.`} />}
        <label className="flex items-center gap-3"><input type="checkbox" className="size-5 accent-pen" checked={f.is_enabled} onChange={(e) => setF({ ...f, is_enabled: e.target.checked })} />Switched on</label>
      </div>}
      <div><Button type="submit" busy={busy === "save"}>{f.id === "new" ? "Connect and test" : "Save"}</Button></div>
    </form>}</Dialog>
  </section>;
}

function Field2({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return <label className="grid gap-1 sm:col-span-2"><span className="font-semibold">{label}</span><textarea className="field code min-h-24" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} /><span className="text-sm text-soft">The presets turn off the model's thinking step, which makes replies slower and costs more.</span></label>;
}

function Models({ provs, models, reload }: { provs: Prov[]; models: M[] | undefined; reload: () => Promise<unknown> }) {
  const me = useMe(), { busy, run } = useAction(), [f, setF] = useState<M | null>(null);
  const put = (m: M, patch: Partial<M>) => { const { id, provider, installed, problem, month, ...body } = { ...m, ...patch }; return api(`/admin/models/${id}`, { method: "PUT", body }); };
  const spend = (models ?? []).reduce((s, m) => s + m.month.cost_usd, 0);
  const local = (models ?? []).filter((m) => !m.provider_id && m.is_enabled), hostedDefault = models?.find((m) => m.is_default)?.provider_id;
  const n = (k: "context_limit" | "credits_per_1k_input" | "credits_per_1k_output" | "fallback_order" | "price_input_usd" | "price_output_usd", label: string, step = "1", hint?: string) => <Text label={label} hint={hint} type="number" min={0} step={step} required value={f![k]} onChange={(e) => setF({ ...f!, [k]: Number(e.target.value) })} />;
  return <section className="mb-12">
    <div className="mb-1 flex flex-wrap items-center justify-between gap-4"><h2>Models</h2><Button kind="plain" onClick={() => setF({ id: "new", name: "", label: "", provider_id: provs[0]?.id ?? null, provider: "", api_model: "", context_limit: 32768, credits_per_1k_input: 1, credits_per_1k_output: 4, price_input_usd: 0, price_output_usd: 0, is_enabled: true, is_default: false, fallback_order: 5, installed: false, problem: "", month: { replies: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 } })}><Plus />Add a model</Button></div>
    <p className="mb-5 max-w-[70ch] text-soft">The default answers first. If it fails, the others are tried in order. Estimated provider bill this month: <b>{usd(spend)}</b>.</p>
    {hostedDefault && local.length > 0 && <div className="mb-4"><Notice tone="warn" action={<Button kind="plain" size="sm" busy={busy === "off"} onClick={() => run("off", async () => { for (const m of local) await put(m, { is_enabled: false }); await reload(); }, "Ollama models switched off")}>Switch them off</Button>}>The default is hosted, but {local.length === 1 ? "an Ollama model is" : `${local.length} Ollama models are`} still on. If this server has no Ollama, they'll only slow down the hand-over to your backup.</Notice></div>}
    {models && <Table label="Models" head={["Model", "Status", "This month", "Credits per 1,000 tokens", "Order", ""]}>{models.map((x) => <tr key={x.id} className="tabular-nums">
      <td><span className="font-medium">{x.label}</span> {x.is_default && <Tag tone="pen">Default</Tag>}<span className="block text-soft">{x.provider || "Ollama in .env"}, <span className="code">{x.api_model || x.name}</span></span></td>
      <td>{!x.is_enabled ? <Tag>Off</Tag> : !x.provider_id && me.data?.demo_engine ? <Tag>Demo replies</Tag> : x.installed ? <Tag tone="good">Ready</Tag> : <><Tag tone="bad">Not answering</Tag>{x.problem && <span className="block text-sm text-soft">{x.problem}</span>}</>}</td>
      <td>{x.month.replies ? <>{num(x.month.replies)} {x.month.replies === 1 ? "reply" : "replies"}<span className="block text-sm text-soft">{tokens(x.month.input_tokens + x.month.output_tokens)} tokens{x.provider_id ? `, ${usd(x.month.cost_usd)}` : ""}</span></> : <span className="text-soft">None yet</span>}</td>
      <td>{x.credits_per_1k_input} in, {x.credits_per_1k_output} out</td><td>{x.fallback_order}</td>
      <td className="text-right"><div className="flex justify-end gap-2">{!x.is_default && x.is_enabled && <Button kind="plain" size="sm" busy={busy === `d${x.id}`} onClick={() => run(`d${x.id}`, async () => { await put(x, { is_default: true }); await reload(); }, `${x.label} is now the default`)}>Make default</Button>}<Button kind="plain" size="sm" aria-label={`Edit ${x.label}`} onClick={() => setF(x)}>Edit</Button></div></td></tr>)}</Table>}
    <Dialog open={!!f} onClose={() => setF(null)} title={f?.id === "new" ? "Add a model" : `Edit ${f?.label}`} wide>{f && <form className="grid gap-4 sm:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); if (await run("s", async () => { await put(f, {}); await reload(); }, "Model saved")) setF(null); }}>
      <Pick label="Runs on" value={f.provider_id ?? ""} onChange={(e) => setF({ ...f, provider_id: e.target.value || null })}>{provs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}<option value="">The Ollama server in .env</option></Pick>
      {f.provider_id ? <Text label="Provider's name for the model" required placeholder="Qwen/Qwen3.5-9B" value={f.api_model} onChange={(e) => setF({ ...f, api_model: e.target.value.trim() })} /> : <Text label="Name in Ollama" required pattern="[\w.:\/\-]+" placeholder="qwen3.5:9b" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}
      <Text label="Name to show" required value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
      {n("context_limit", "Context limit, in tokens")}
      {n("credits_per_1k_input", "Credits for 1,000 tokens read", "0.1")}{n("credits_per_1k_output", "Credits for 1,000 tokens written", "0.1")}
      {f.provider_id && <>{n("price_input_usd", "Provider price per million tokens read, US$", "0.01")}{n("price_output_usd", "Provider price per million tokens written, US$", "0.01", "Only used to estimate your bill.")}</>}
      {n("fallback_order", "Order", "1", "Lower numbers are tried first.")}
      <div className="grid content-end gap-3"><label className="flex items-center gap-3"><input type="checkbox" className="size-5 accent-pen" checked={f.is_enabled} onChange={(e) => setF({ ...f, is_enabled: e.target.checked })} />Switched on</label><label className="flex items-center gap-3"><input type="checkbox" className="size-5 accent-pen" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} />Use as the default</label></div>
      <div className="flex flex-wrap gap-3 sm:col-span-2"><Button type="submit" busy={busy === "s"}>Save model</Button>{f.id !== "new" && !f.is_default && <Button kind="plain" onClick={() => { if (confirm(`Remove ${f.label} from the list?`)) run("rm", async () => { await api(`/admin/models/${f.id}`, { method: "DELETE" }); setF(null); await reload(); }, "Model removed"); }}>Remove</Button>}</div>
    </form>}</Dialog>
  </section>;
}

function SearchPanel({ provs, s, reload }: { provs: Prov[]; s: Search | undefined; reload: () => Promise<unknown> }) {
  const { busy, run } = useAction(), [f, setF] = useState<{ provider_id: string; model: string } | null>(null);
  if (!s) return null;
  const current = provs.find((p) => p.id === s.provider_id);
  return <section className="rounded-lg bg-desk p-5 sm:p-6">
    <h2>Document search</h2>
    <p className="mb-4 mt-1 max-w-[70ch] text-soft">Uploaded documents are split into passages and turned into numbers by an embedding model, so assistants can find the passages that answer a question.</p>
    {!current && s.engine === "hosted" ? <div className="mb-4"><Notice tone="bad">Not set up. Uploaded documents can't be read until you choose a provider for search.</Notice></div> : <p className="mb-4">Now using <b>{current ? `${s.model} from ${current.name}` : s.local_model ? `${s.local_model} on the Ollama server in .env` : "demo search, which matches words but not meaning"}</b>.</p>}<p className="mb-4">{s.waiting > 0 && `${s.waiting} ${s.waiting === 1 ? "document is" : "documents are"} waiting to be read.`}</p>
    {f ? <form className="grid gap-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run("s", async () => { const r = await api<{ reindexing: number }>("/admin/search", { method: "PUT", body: { provider_id: f.provider_id || null, model: f.model } }); setF(null); await reload(); return r; }, "Search setting saved"); }}>
      <Pick label="Provider" value={f.provider_id} onChange={(e) => setF({ ...f, provider_id: e.target.value })}>{provs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}<option value="">The Ollama server in .env</option></Pick>
      {f.provider_id && <Text label="Embedding model" required placeholder="Qwen/Qwen3-Embedding-0.6B" value={f.model} onChange={(e) => setF({ ...f, model: e.target.value.trim() })} />}
      <div className="flex items-end gap-3"><Button type="submit" busy={busy === "s"}>Save and read documents again</Button><Button kind="plain" onClick={() => setF(null)}>Cancel</Button></div>
      <p className="text-soft sm:col-span-3">The app checks the model works before switching. Search answers from fewer documents until they've all been read again.</p>
    </form> : <div className="flex flex-wrap gap-3"><Button kind="plain" onClick={() => setF({ provider_id: s.provider_id ?? provs[0]?.id ?? "", model: s.model || "Qwen/Qwen3-Embedding-0.6B" })}>Change</Button><Button kind="plain" busy={busy === "r"} onClick={() => run("r", async () => { await api("/admin/search/reindex", { method: "POST" }); await reload(); }, "Documents queued to be read again")}>Read all documents again</Button></div>}
  </section>;
}

export default function AiModels() {
  const p = useApi<{ providers: Prov[]; presets: Preset[] }>("/admin/providers"), m = useApi<M[]>("/admin/models"), s = useApi<Search>("/admin/search");
  const reload = () => Promise.all([p.mutate(), m.mutate(), s.mutate()]);
  return <><h1 className="mb-8">AI models</h1>
    <Load of={p}>{p.data && <>
      <Providers presets={p.data.presets} provs={p.data.providers} reload={reload} search={s.data} />
      <Load of={m}><Models provs={p.data.providers} models={m.data} reload={reload} /></Load>
      <Load of={s}><SearchPanel provs={p.data.providers} s={s.data} reload={reload} /></Load>
    </>}</Load></>;
}
