"use client";
import { useElapsed } from "@/components/ui/Spinner";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import Choice from "@/components/ui/Choice";
import { Group, Row } from "@/components/ui/List";
import Sheet from "@/components/ui/Sheet";
import Switch from "@/components/ui/Switch";
import { api, S } from "@/lib/api";
import { msgOf } from "@/lib/ui";

type Preset = S["PresetOut"];
const CUSTOM = "__custom";
const blankModel = { tier: "default" as const, context_window: 128000, price_in: 0, price_out: 0, price_cached: 0, max_output: 8192, supports_tools: true };

/** Add a provider in three short steps: pick it, paste the key, tick the models. Prices and limits are advanced and optional. */
export function AddProvider({ open, onOpenChange, presets, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; presets: Preset[]; onDone: () => void }) {
  const [pick, setPick] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", base_url: "", api_key: "", kind: "openai" as "openai" | "anthropic" });
  const [pid, setPid] = useState<string | null>(null);
  const [found, setFound] = useState<string[] | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [manual, setManual] = useState("");
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);

  const reset = () => { setPick(null); setForm({ name: "", base_url: "", api_key: "", kind: "openai" }); setPid(null); setFound(null); setChosen(new Set()); setManual(""); setErr(null); setBusy(false); };
  const close = (o: boolean) => { onOpenChange(o); if (!o) setTimeout(reset, 250); };
  const choose = (v: string) => { setPick(v); const p = presets.find((x) => x.name === v); setForm((f) => (p ? { ...f, name: p.name, base_url: p.base_url, kind: p.kind } : { ...f, name: "", base_url: "", kind: "openai" })); };

  const connect = async () => {
    setBusy(true); setErr(null);
    try {
      const p = await api.post("/api/providers", { json: { name: form.name, kind: form.kind, base_url: form.base_url, api_key: form.api_key } as S["ProviderIn"] });
      setPid(p.id);
      let ids: string[] = [];
      try { ids = await api.get("/api/providers/{pid}/remote-models", { path: { pid: p.id } }); } catch { /* some providers do not list models: manual entry below */ }
      setFound(ids); setChosen(new Set(ids.slice(0, 1))); onDone();
    } catch (e) { setErr(msgOf(e)); } finally { setBusy(false); }
  };
  const addModels = async () => {
    if (!pid) return;
    const ids = [...chosen, ...(manual.trim() ? [manual.trim()] : [])];
    setBusy(true); setErr(null);
    try { for (const m of ids) await api.post("/api/models", { json: { provider_id: pid, model_id: m, label: m, ...blankModel } as S["ModelIn"] }); onDone(); close(false); } catch (e) { setErr(msgOf(e)); } finally { setBusy(false); }
  };

  const custom = pick === CUSTOM;
  return (
    <Sheet open={open} onOpenChange={close} title="Add a provider">
      <div className="xsheet-h"><h3>{found ? "Which models?" : "Add a provider"}</h3></div>
      {!found && <>
        <Choice label="Provider" value={pick} onChange={choose} options={[...presets.map((p) => ({ value: p.name, icon: "cpu", title: p.name })), { value: CUSTOM, icon: "sliders", title: "Other", note: "Any OpenAI-compatible API" }]} />
        {pick && (
          <div className="stack" style={{ gap: 12 }}>
            {custom && <><label className="xfield"><span>Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="My provider" /></label>
              <label className="xfield"><span>Base URL</span><input inputMode="url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.example.com/v1" /></label></>}
            <label className="xfield"><span>API key</span><input type="password" autoComplete="off" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="Paste key" /><small>Stored encrypted. It never comes back to the browser.</small></label>
          </div>
        )}
        {err && <div className="banner" role="alert">{err}</div>}
        <button className="btn primary wide" disabled={!pick || !form.name || !form.base_url || busy} onClick={connect}>{busy ? <Icon n="spin" spin /> : null}Connect</button>
      </>}
      {found && <>
        {found.length > 0 ? (
          <Group>{found.slice(0, 60).map((m) => <Row key={m} title={m} right={<Switch label={m} checked={chosen.has(m)} onChange={(v) => setChosen((c) => { const n = new Set(c); v ? n.add(m) : n.delete(m); return n; })} />} />)}</Group>
        ) : <p className="xhint">This provider did not list its models. Type the model ID.</p>}
        {(found.length === 0 || found.length > 60) && <label className="xfield"><span>{found.length ? "Another model ID" : "Model ID"}</span><input value={manual} onChange={(e) => setManual(e.target.value)} placeholder="e.g. deepseek-chat" /></label>}
        {err && <div className="banner" role="alert">{err}</div>}
        <button className="btn primary wide" disabled={busy || (chosen.size === 0 && !manual.trim())} onClick={addModels}>Add {chosen.size + (manual.trim() ? 1 : 0)} {chosen.size + (manual.trim() ? 1 : 0) === 1 ? "model" : "models"}</button>
      </>}
    </Sheet>
  );
}

/** One model: check it works, make it the default, change limits and prices (advanced), remove. */
export function ModelSheet({ m, providerName, isDefault, onClose, onChange }: { m: S["ModelOut"] | null; providerName: string; isDefault: boolean; onClose: () => void; onChange: () => void }) {
  const [test, setTest] = useState<{ s: "idle" | "run" | "ok" | "err"; msg?: string }>({ s: "idle" });
  const secs = useElapsed(test.s === "run");
  const [f, setF] = useState<S["ModelOut"] | null>(null), [err, setErr] = useState<string | null>(null), [sure, setSure] = useState(false);
  useEffect(() => { if (m) { setF(m); setTest({ s: "idle" }); setSure(false); setErr(null); } }, [m?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const cur = f && m && f.id === m.id ? f : m;
  if (!cur) return <Sheet open={false} onOpenChange={onClose} title="Model"><span /></Sheet>;
  const num = (k: "context_window" | "max_output" | "price_in" | "price_out" | "price_cached", step?: string) => (
    <label className="xfield"><span>{{ context_window: "Context", max_output: "Max output", price_in: "Input", price_out: "Output", price_cached: "Cached" }[k]}</span>
      <input type="number" inputMode={step ? "decimal" : "numeric"} step={step} min={0} value={cur[k]} onChange={(e) => setF({ ...cur, [k]: +e.target.value })} /></label>);
  const save = async () => { try { setErr(null); await api.put("/api/models/{mid}", { path: { mid: cur.id }, json: { provider_id: cur.provider_id, model_id: cur.model_id, label: cur.label, tier: cur.tier, context_window: cur.context_window, price_in: cur.price_in, price_out: cur.price_out, price_cached: cur.price_cached, max_output: cur.max_output, supports_tools: cur.supports_tools } as S["ModelIn"] }); onChange(); onClose(); } catch (e) { setErr(msgOf(e)); } };
  const del = async () => { try { await api.delete("/api/models/{mid}", { path: { mid: cur.id } }); onChange(); onClose(); } catch (e) { setErr(msgOf(e)); } };
  const run = async () => { setTest({ s: "run" }); try { const r = await api.post("/api/models/{mid}/test", { path: { mid: cur.id } }); setTest(r.ok ? { s: "ok" } : { s: "err", msg: r.error ?? "It did not answer" }); } catch (e) { setTest({ s: "err", msg: msgOf(e) }); } };
  return (
    <Sheet open={!!m} onOpenChange={(o) => !o && onClose()} title={cur.label}>
      <div className="xsheet-h"><h3>{cur.label}</h3></div>
      <Group>
        <Row icon="cpu" title={cur.model_id} sub={providerName} />
        <Row icon={test.s === "run" ? "spin" : test.s === "ok" ? "check" : test.s === "err" ? "alert" : "zap"} tone={test.s === "ok" ? "ok" : test.s === "err" ? "err" : undefined} title={test.s === "ok" ? "It answers" : test.s === "err" ? "It did not answer" : "Check that it works"} sub={test.s === "err" ? test.msg : test.s === "run" ? `Waiting for ${providerName}…${secs >= 3 ? ` ${secs}s` : ""}` : undefined} onClick={test.s === "run" ? undefined : run} chev={test.s !== "run"} />
        <Row icon="star" title="Default for chat" right={isDefault ? <span className="xs">Default</span> : <button className="btn sm" onClick={async () => { const r = await api.get("/api/config/roles"); await api.put("/api/config/roles", { json: { ...r, chat: cur.id } }); onChange(); }}>Make default</button>} />
      </Group>
      <details className="xdisc"><summary><Icon n="sliders" />Limits and prices<Icon n="down" size={18} /></summary>
        <div className="xlimits">
          <div className="xgrid2"><span className="xgl"><Icon n="layers" size={15} />Tokens</span>{num("context_window")}{num("max_output")}</div>
          <div className="xgrid3"><span className="xgl"><Icon n="coin" size={15} />$ per 1M tokens <i>0 = not tracked</i></span>{num("price_in", "0.01")}{num("price_out", "0.01")}{num("price_cached", "0.01")}</div>
          <button className="btn primary" onClick={save}>Save</button></div></details>
      {err && <div className="banner" role="alert">{err}</div>}
      {sure ? <div className="xbtns"><button className="btn wide" onClick={() => setSure(false)}>Keep it</button><button className="btn wide danger" onClick={del}>Remove model</button></div>
        : <button className="btn danger wide" onClick={() => setSure(true)}><Icon n="trash" size={16} />Remove</button>}
    </Sheet>
  );
}
