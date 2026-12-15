"use client";
import { useState } from "react";
import { api, S } from "@/lib/api";
import Segmented from "@/components/ui/Segmented";
import { Err, F, msgOf, Page, useGet } from "@/lib/ui";

type Tab = "connected" | "catalog" | "discover" | "custom";
type Policy = "allow" | "ask" | "deny";
const blankCustom = { slug: "", name: "", transport: "stdio" as "stdio" | "http", command: "", args: "", url: "", env: "" };

const parseEnv = (s: string) => Object.fromEntries(s.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const i = l.indexOf("="); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));

export default function Connectors() {
  const cat = useGet("/api/mcp/catalog"), srv = useGet("/api/mcp/servers", undefined, 8000);
  const [tab, setTab] = useState<Tab>("connected");
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState<string | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [q, setQ] = useState(""), [found, setFound] = useState<S["RegistryServer"][]>([]);
  const [custom, setCustom] = useState(blankCustom);
  const run = async (key: string, fn: () => Promise<unknown>) => { try { setErr(null); setBusy(key); await fn(); srv.reload(); cat.reload(); } catch (e) { setErr(msgOf(e)); } setBusy(null); };
  const search = () => run("q", async () => setFound(await api.get("/api/mcp/registry-search", { query: { q } })));

  const addAndConnect = (body: S["McpIn"]) => run(body.slug, async () => {
    const created = await api.post("/api/mcp/servers", { json: body });
    const r = await api.post("/api/mcp/servers/{mid}/connect", { path: { mid: created.id } });
    if (r.status === "error") throw new Error(r.last_error ?? "connection failed");
    setTab("connected");
  });
  const setPolicy = (s: S["McpServerOut"], tool: string, v: string) => {
    const p: Record<string, Policy> = { ...s.tool_policy }; if (v) p[tool] = v as Policy; else delete p[tool];
    return run(s.id, () => api.patch("/api/mcp/servers/{mid}", { path: { mid: s.id }, json: { tool_policy: p } }));
  };

  return (
    <Page title="Connectors" sub="Connect the apps your agent works in (MCP servers). Catalog entries are hand-picked starting points, not guaranteed trusted — you approve every connection.">
      <Err msg={err} />
      <Segmented role="tablist" label="Connectors" value={tab} onChange={setTab} options={(["connected", "catalog", "discover", "custom"] as const).map((t) => ({ value: t, label: t[0].toUpperCase() + t.slice(1) }))} />

      {tab === "connected" && <div className="list">
        {srv.data?.map((s) => (
          <div key={s.id} className="card">
            <div className="item"><div className="grow"><b>{s.name}</b> <span className={"pill " + (s.status === "error" ? "err" : s.status === "connected" ? "ok" : "")}>{s.status}</span> <span className="pill">{s.transport}</span>
              <div className="muted small clip">{s.transport === "stdio" ? `${s.command} ${s.args.join(" ")}` : s.url}</div>{s.last_error && <div className="errtext small">{s.last_error}</div>}</div>
              <div className="row wrap">
                <button className="btn" disabled={busy === s.id} onClick={() => run(s.id, () => api.post("/api/mcp/servers/{mid}/connect", { path: { mid: s.id } }))}>{s.status === "connected" ? "Refresh tools" : "Connect"}</button>
                {s.status === "connected" && <button className="btn" onClick={() => run(s.id, () => api.post("/api/mcp/servers/{mid}/disconnect", { path: { mid: s.id } }))}>Disconnect</button>}
                <button className="btn danger" onClick={() => confirm("Remove integration?") && run(s.id, () => api.delete("/api/mcp/servers/{mid}", { path: { mid: s.id } }))}>Remove</button>
              </div></div>
            {s.tools.length > 0 && <details><summary className="muted small">{s.tools.length} tools — per-tool permissions (default: read-only tools allowed, others ask)</summary>
              {s.tools.map((t) => (
                <div key={t.name} className="item small"><div className="grow"><b>{t.name}</b> {t.readonly && <span className="pill">read-only</span>}<div className="muted clip">{t.description}</div></div>
                  <select className="sel" aria-label={`Policy for ${t.name}`} value={s.tool_policy?.[t.name] ?? ""} onChange={(e) => setPolicy(s, t.name, e.target.value)}>
                    <option value="">default</option><option value="allow">always allow</option><option value="ask">always ask</option><option value="deny">deny</option></select></div>))}</details>}
          </div>))}
        {srv.data?.length === 0 && <div className="muted">Nothing connected. Pick something from the Catalog.</div>}
      </div>}

      {tab === "catalog" && <>
        <p className="muted small">{cat.data?.note}</p>
        <div className="grid">{cat.data?.entries.map((e) => {
          const args = e.args ?? [], env = e.env ?? [];
          return (
            <div key={e.id} className="card">
              <div className="item"><div><b>{e.name}</b> <span className="pill">{e.category}</span> {!e.verified && <span className="pill" title="Not verified in this build">unverified</span>}</div>{e.installed && <span className="pill ok">{e.installed}</span>}</div>
              <p className="muted small">{e.description}</p>
              <div className="muted small clip">{e.transport === "stdio" ? `${e.command} ${args.join(" ")}` : e.url}</div>
              {e.auth === "oauth" ? <div className="muted small">Requires OAuth — not supported in this build.</div> : (
                <>
                  {args.some((a) => a.startsWith("/path") || a.includes("user:pass")) && <F label="Last argument (edit)"><input value={form[e.id + "_arg"] ?? args[args.length - 1]} onChange={(ev) => setForm({ ...form, [e.id + "_arg"]: ev.target.value })} /></F>}
                  {env.map((k) => <F key={k} label={k}><input type="password" autoComplete="off" value={form[e.id + k] ?? ""} onChange={(ev) => setForm({ ...form, [e.id + k]: ev.target.value })} /></F>)}
                  <button className="btn primary" style={{ marginTop: 8 }} disabled={busy === e.id || !!e.installed} onClick={() => {
                    const a = [...args]; if (form[e.id + "_arg"]) a[a.length - 1] = form[e.id + "_arg"];
                    addAndConnect({ slug: e.id, name: e.name, description: e.description, transport: e.transport, command: e.command, args: a, url: e.url, catalog_id: e.id,
                      env: Object.fromEntries(env.map((k) => [k, form[e.id + k] ?? ""]).filter(([, v]) => v)) } as S["McpIn"]);
                  }}>{busy === e.id ? "Connecting… (first run may download packages)" : "Add & connect"}</button>
                </>)}
            </div>); })}</div></>}

      {tab === "discover" && <>
        <p className="muted small">Searches the official MCP Registry. Results are <b>untrusted</b>: review the source before adding via “Custom”.</p>
        <div className="row"><input className="grow" aria-label="Search registry" placeholder="Search registry (min 2 chars)…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && q.length >= 2 && search()} />
          <button className="btn primary" disabled={q.length < 2} onClick={search}>Search</button></div>
        <div className="list">{found.map((f) => {
          const name = f.name ?? "", pkg = f.packages?.[0], remote = f.remotes?.[0];
          return (
            <div key={name} className="card"><b>{name}</b> <span className="muted small">{f.version}</span><p className="muted small">{f.description}</p>
              <div className="small">{f.remotes?.map((r) => <div key={r}>remote: <code className="inline">{r}</code></div>)}{f.packages?.map((p) => <div key={p.id}>{p.registry}: <code className="inline">{p.id}</code></div>)}{f.repository && <div className="muted">{f.repository}</div>}</div>
              <button className="btn" style={{ marginTop: 8 }} onClick={() => { setCustom({ ...custom, slug: (name.split("/").pop() ?? "").toLowerCase().replace(/[^a-z0-9-]/g, "-").slice(0, 30), name, transport: remote ? "http" : "stdio", url: remote ?? "", command: pkg?.registry === "npm" ? "npx" : pkg?.registry === "pypi" ? "uvx" : "", args: pkg ? ((pkg.registry === "npm" ? "-y " : "") + pkg.id) : "" }); setTab("custom"); }}>Use in Custom form</button></div>); })}</div></>}

      {tab === "custom" && <div className="card">
        <p className="muted small">⚠ A stdio server runs a program on this machine with your user's permissions. Only add servers you trust.</p>
        <div className="form">
          <F label="Slug (a-z, 0-9, -)"><input value={custom.slug} onChange={(e) => setCustom({ ...custom, slug: e.target.value })} /></F>
          <F label="Name"><input value={custom.name} onChange={(e) => setCustom({ ...custom, name: e.target.value })} /></F>
          <F label="Transport"><select value={custom.transport} onChange={(e) => setCustom({ ...custom, transport: e.target.value as "stdio" | "http" })}><option value="stdio">stdio (local command)</option><option value="http">Streamable HTTP (URL)</option></select></F>
          {custom.transport === "stdio" ? <><F label="Command"><input value={custom.command} onChange={(e) => setCustom({ ...custom, command: e.target.value })} placeholder="npx" /></F><F label="Arguments (space separated)"><input value={custom.args} onChange={(e) => setCustom({ ...custom, args: e.target.value })} /></F></>
            : <F label="URL"><input value={custom.url} onChange={(e) => setCustom({ ...custom, url: e.target.value })} placeholder="https://…/mcp" /></F>}
        </div>
        <F label={custom.transport === "stdio" ? "Environment variables (KEY=value per line)" : "HTTP headers (Name=value per line)"}><textarea rows={3} value={custom.env} onChange={(e) => setCustom({ ...custom, env: e.target.value })} /></F>
        <div style={{ marginTop: 10 }}><button className="btn primary" disabled={!custom.slug || !custom.name} onClick={() => addAndConnect({ slug: custom.slug, name: custom.name, transport: custom.transport, command: custom.command || null, args: custom.args.split(" ").filter(Boolean), url: custom.url || null, env: parseEnv(custom.env) } as S["McpIn"])}>Add & connect</button></div>
      </div>}
    </Page>
  );
}
