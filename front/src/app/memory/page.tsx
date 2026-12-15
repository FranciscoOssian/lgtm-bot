"use client";
import { useState } from "react";
import { ago, api } from "@/lib/api";
import { Err, msgOf, Page, useGet } from "@/lib/ui";

const KINDS = ["profile", "episodic", "semantic", "project", "procedural"];
type Mode = "hybrid" | "keyword" | "semantic";

export default function Memory() {
  const [q, setQ] = useState(""), [mode, setMode] = useState<Mode>("hybrid"), [kind, setKind] = useState("");
  const { data, error, reload } = useGet("/api/memories", { query: { ...(q ? { q, mode } : {}), ...(kind ? { kind } : {}) } });
  const [txt, setTxt] = useState(""), [nk, setNk] = useState("semantic"), [edit, setEdit] = useState<{ id: string; text: string } | null>(null);
  const [err, setErr] = useState<string | null>(null), [info, setInfo] = useState("");
  const run = async (fn: () => Promise<unknown>) => { try { setErr(null); await fn(); reload(); } catch (e) { setErr(msgOf(e)); } };
  return (
    <Page title="Memory" sub="Everything the agent remembers about you. Inspect, correct or delete — retrieval is hybrid (keywords + embeddings)." actions={
      <button className="btn" onClick={() => run(async () => { const r = await api.post("/api/memories/reembed"); setInfo(`Embedded ${r.embedded} memories`); })}>Re-embed all</button>}>
      <Err msg={err || error} />{info && <div className="muted small">{info}</div>}
      <div className="row wrap">
        <input className="grow" aria-label="Search memories" placeholder="Search memories…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="sel" aria-label="Search mode" value={mode} onChange={(e) => setMode(e.target.value as Mode)}><option>hybrid</option><option>keyword</option><option>semantic</option></select>
        <select className="sel" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All kinds</option>{KINDS.map((k) => <option key={k}>{k}</option>)}</select>
      </div>
      <div className="card"><div className="row wrap">
        <input className="grow" aria-label="New memory" placeholder="Add a memory manually…" value={txt} onChange={(e) => setTxt(e.target.value)} />
        <select className="sel" aria-label="New memory kind" value={nk} onChange={(e) => setNk(e.target.value)}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select>
        <button className="btn primary" disabled={!txt.trim()} onClick={() => run(async () => { await api.post("/api/memories", { json: { text: txt, kind: nk } }); setTxt(""); })}>Add</button></div></div>
      <div className="list">
        {data?.map((m) => (
          <div key={m.id} className="card item">
            <div className="grow">
              <span className="pill">{m.kind}</span> <span className="muted small">{m.source} · {ago(m.created_at)}{m.embedded ? " · embedded" : ""}{m.score ? ` · score ${m.score}` : ""}</span>
              {edit && edit.id === m.id ? <textarea rows={3} aria-label="Edit memory" value={edit.text} onChange={(e) => setEdit({ id: edit.id, text: e.target.value })} /> : <div className="pre">{m.text}</div>}
            </div>
            <div className="row wrap">
              {edit && edit.id === m.id
                ? <button className="btn primary" onClick={() => run(async () => { await api.put("/api/memories/{mid}", { path: { mid: m.id }, json: { text: edit.text, kind: m.kind, project: m.project } }); setEdit(null); })}>Save</button>
                : <button className="btn" onClick={() => setEdit({ id: m.id, text: m.text })}>Edit</button>}
              <button className="btn danger" onClick={() => run(() => api.delete("/api/memories/{mid}", { path: { mid: m.id } }))}>Delete</button>
            </div>
          </div>
        ))}
        {data?.length === 0 && <div className="muted">Nothing here yet. Memories are saved when you ask the agent to remember something, or extracted in batches from your conversations.</div>}
      </div>
    </Page>
  );
}
