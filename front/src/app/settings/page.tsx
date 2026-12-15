"use client";
import { useState } from "react";
import { api, fmtCost, RULE_CATS, S } from "@/lib/api";
import Segmented from "@/components/ui/Segmented";
import { Err, F, msgOf, Page, useGet } from "@/lib/ui";

type Role = keyof S["RolesConfig"];
const ROLES: [Role, string][] = [["chat", "Default chat"], ["reasoning", "Complex reasoning"], ["extraction", "Memory extraction / classification"], ["summarization", "Summaries"], ["embedding", "Embeddings (OpenAI-compatible only)"]];
const blankProv = { name: "", kind: "openai", base_url: "", api_key: "" };
const blankModel = { provider_id: "", model_id: "", label: "", tier: "default", context_window: 128000, price_in: 0, price_out: 0, price_cached: 0, max_output: 8192, supports_tools: true };
const OPT: Record<string, string> = { allow: "Do it", ask: "Ask me", block: "Never" };

export default function Settings() {
  const prov = useGet("/api/providers"), models = useGet("/api/models"), presets = useGet("/api/presets");
  const rules = useGet("/api/config/rules"), agent = useGet("/api/config/agent"), roles = useGet("/api/config/roles"), routing = useGet("/api/config/routing"), stt = useGet("/api/config/stt");
  const [err, setErr] = useState<string | null>(null);
  const [np, setNp] = useState(blankProv);
  const [nm, setNm] = useState(blankModel);
  const [remote, setRemote] = useState<string[]>([]);
  const [testRes, setTestRes] = useState<Record<string, string>>({});
  const [sttKey, setSttKey] = useState(""), [lang, setLang] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>) => { try { setErr(null); await f(); } catch (e) { setErr(msgOf(e)); } };

  return (
    <Page title="Settings" sub="Decide how independent your agent is, and which models and keys it uses. Keys are encrypted at rest and never sent back to the browser.">
      <Err msg={err} />
      <section className="card">
        <h3>Autonomy</h3>
        <p className="muted small">Set once, applies everywhere (chats, scheduled work, background follow-ups). “Ask” sends you an approval request, in the chat or in your Inbox when the agent is working on its own. Some things are never automatic: it never asks for or types passwords, and shell commands are not sandboxed, so keep “Run commands” on Ask unless you trust the model.</p>
        <div className="rules">
          {RULE_CATS.map(({ key, label, hint }) => { const v = rules.data?.[key] ?? "ask"; return (
            <div key={key} className="rule"><div><b>{label}</b><div className="muted small">{hint}</div></div>
              <Segmented label={label} value={v as "allow" | "ask" | "block"} options={[{ value: "allow", label: OPT.allow, tone: "ok" }, { value: "ask", label: OPT.ask }, { value: "block", label: OPT.block, tone: "err" }]}
                onChange={(o) => run(async () => { await api.put("/api/config/rules", { json: { ...rules.data, [key]: o } as S["RulesConfig"] }); rules.reload(); })} /></div>); })}
        </div>
        <div className="form"><F label="Agent name" hint="Shown in the sidebar"><input defaultValue={agent.data?.name ?? ""} key={agent.data?.name ?? "n"} placeholder="Agent" onBlur={(e) => run(async () => { await api.put("/api/config/agent", { json: { ...agent.data, name: e.target.value } }); agent.reload(); window.dispatchEvent(new Event("convs-changed")); window.location.reload(); })} /></F></div>
      </section>

      <section className="card">
        <h3>Providers</h3>
        <div className="list">
          {prov.data?.map((p) => (
            <div key={p.id} className="item">
              <div className="grow"><b>{p.name}</b> <span className="pill">{p.kind}</span><div className="muted small clip">{p.base_url} · key {p.key_hint || "none"}</div></div>
              <div className="row">
                <button className="btn" onClick={() => run(async () => { setRemote(await api.get("/api/providers/{pid}/remote-models", { path: { pid: p.id } })); setNm({ ...nm, provider_id: p.id }); })}>Fetch models</button>
                <button className="btn danger" onClick={() => confirm("Delete provider and its models?") && run(async () => { await api.delete("/api/providers/{pid}", { path: { pid: p.id } }); prov.reload(); models.reload(); })}>Delete</button>
              </div>
            </div>
          ))}
          {prov.data?.length === 0 && <div className="muted">No providers yet. Add one below (e.g. DeepSeek).</div>}
        </div>
        <div className="form">
          <F label="Preset"><select value="" onChange={(e) => { const p = presets.data?.find((x) => x.name === e.target.value); if (p) setNp({ ...np, name: p.name, kind: p.kind, base_url: p.base_url }); }}>
            <option value="">Choose…</option>{presets.data?.map((p) => <option key={p.name}>{p.name}</option>)}</select></F>
          <F label="Name"><input value={np.name} onChange={(e) => setNp({ ...np, name: e.target.value })} /></F>
          <F label="Type"><select value={np.kind} onChange={(e) => setNp({ ...np, kind: e.target.value })}><option value="openai">OpenAI-compatible</option><option value="anthropic">Anthropic</option></select></F>
          <F label="Base URL"><input inputMode="url" value={np.base_url} onChange={(e) => setNp({ ...np, base_url: e.target.value })} placeholder="https://api.deepseek.com" /></F>
          <F label="API key"><input type="password" autoComplete="off" value={np.api_key} onChange={(e) => setNp({ ...np, api_key: e.target.value })} /></F>
          <button className="btn primary" disabled={!np.name || !np.base_url} onClick={() => run(async () => { await api.post("/api/providers", { json: np as S["ProviderIn"] }); setNp(blankProv); prov.reload(); })}>Add provider</button>
        </div>
      </section>

      <section className="card">
        <h3>Models</h3>
        <div className="list">
          {models.data?.map((m) => (
            <div key={m.id} className="item">
              <div className="grow"><b>{m.label}</b> <span className="pill">{m.tier}</span><div className="muted small">{prov.data?.find((p) => p.id === m.provider_id)?.name} · {m.model_id} · ctx {m.context_window} · in {fmtCost(m.price_in)}/1M · out {fmtCost(m.price_out)}/1M {testRes[m.id] && <b> · {testRes[m.id]}</b>}</div></div>
              <div className="row">
                <button className="btn" onClick={() => run(async () => { setTestRes((t) => ({ ...t, [m.id]: "testing…" })); const r = await api.post("/api/models/{mid}/test", { path: { mid: m.id } }); setTestRes((t) => ({ ...t, [m.id]: r.ok ? "✓ works" : "✗ " + r.error })); })}>Test</button>
                <button className="btn danger" onClick={() => run(async () => { await api.delete("/api/models/{mid}", { path: { mid: m.id } }); models.reload(); })}>Delete</button>
              </div>
            </div>
          ))}
        </div>
        <div className="form">
          <F label="Provider"><select value={nm.provider_id} onChange={(e) => setNm({ ...nm, provider_id: e.target.value })}><option value="">Choose…</option>{prov.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></F>
          <F label="Model ID"><input list="remote" value={nm.model_id} onChange={(e) => setNm({ ...nm, model_id: e.target.value, label: nm.label || e.target.value })} placeholder="deepseek-chat" /><datalist id="remote">{remote.map((r) => <option key={r} value={r} />)}</datalist></F>
          <F label="Label"><input value={nm.label} onChange={(e) => setNm({ ...nm, label: e.target.value })} /></F>
          <F label="Tier" hint="Used by optional auto-routing"><select value={nm.tier} onChange={(e) => setNm({ ...nm, tier: e.target.value })}><option>light</option><option>default</option><option>complex</option></select></F>
          <F label="Context window"><input type="number" inputMode="numeric" value={nm.context_window} onChange={(e) => setNm({ ...nm, context_window: +e.target.value })} /></F>
          <F label="Max output tokens"><input type="number" inputMode="numeric" value={nm.max_output} onChange={(e) => setNm({ ...nm, max_output: +e.target.value })} /></F>
          <F label="Price in ($/1M tokens)" hint="Copy from your provider's pricing page"><input type="number" inputMode="decimal" step="0.01" value={nm.price_in} onChange={(e) => setNm({ ...nm, price_in: +e.target.value })} /></F>
          <F label="Price out ($/1M)"><input type="number" inputMode="decimal" step="0.01" value={nm.price_out} onChange={(e) => setNm({ ...nm, price_out: +e.target.value })} /></F>
          <F label="Price cached input ($/1M)"><input type="number" inputMode="decimal" step="0.01" value={nm.price_cached} onChange={(e) => setNm({ ...nm, price_cached: +e.target.value })} /></F>
          <button className="btn primary" disabled={!nm.provider_id || !nm.model_id} onClick={() => run(async () => { await api.post("/api/models", { json: nm as S["ModelIn"] }); models.reload(); roles.reload(); })}>Add model</button>
        </div>
      </section>

      <section className="card">
        <h3>Model roles & routing</h3>
        <p className="muted small">Different jobs can use different models. Cheap models are fine for extraction and summaries.</p>
        <div className="form">
          {ROLES.map(([k, l]) => (
            <F key={k} label={l}><select value={roles.data?.[k] ?? ""} onChange={(e) => run(async () => { await api.put("/api/config/roles", { json: { ...roles.data, [k]: e.target.value || null } }); roles.reload(); })}>
              <option value="">{k === "embedding" ? "None (keyword memory search only)" : "Same as default"}</option>{models.data?.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></F>
          ))}
        </div>
        <label className="check"><input type="checkbox" checked={!!routing.data?.auto} onChange={(e) => run(async () => { await api.put("/api/config/routing", { json: { auto: e.target.checked } }); routing.reload(); })} />
          <span>Auto-routing (rule-based: picks light / default / complex tier per message; every decision is logged in Activity; your explicit model choice always wins)</span></label>
      </section>

      <section className="card">
        <h3>Voice (speech-to-text)</h3>
        <p className="muted small">Streaming transcription via Deepgram. Key is stored encrypted; audio goes browser → this backend → provider. Microphone access needs HTTPS (localhost is fine).</p>
        <div className="form">
          <F label="Deepgram API key" hint={stt.data?.key_hint ? `Current: ${stt.data.key_hint}` : "Not set"}><input type="password" autoComplete="off" value={sttKey} onChange={(e) => setSttKey(e.target.value)} /></F>
          <F label="Language"><input value={lang ?? stt.data?.language ?? "pt-BR"} onChange={(e) => setLang(e.target.value)} /></F>
          <button className="btn primary" onClick={() => run(async () => { await api.put("/api/config/stt", { json: { provider: "deepgram", language: lang ?? stt.data?.language ?? "pt-BR", api_key: sttKey || null } }); setSttKey(""); setLang(null); stt.reload(); })}>Save voice settings</button>
        </div>
      </section>
    </Page>
  );
}
