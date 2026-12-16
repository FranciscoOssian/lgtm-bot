"use client";
import { useMemo, useState } from "react";
import Icon from "@/components/Icons";
import Chips from "@/components/ui/Chips";
import { Group, Row } from "@/components/ui/List";
import Sheet from "@/components/ui/Sheet";
import { ago, api, S } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";
import { useFresh } from "@/lib/hooks/useFresh";

const KINDS: { value: string; label: string; icon: string }[] = [
  { value: "profile", label: "About you", icon: "user" }, { value: "semantic", label: "Facts", icon: "idea" }, { value: "project", label: "Projects", icon: "layers" },
  { value: "procedural", label: "How you like things", icon: "list" }, { value: "episodic", label: "Moments", icon: "history" },
];
const kind = (k: string) => KINDS.find((x) => x.value === k) ?? KINDS[1];

function MemorySheet({ m, onClose, onChange }: { m: S["MemoryOut"] | null; onClose: () => void; onChange: () => void }) {
  const [text, setText] = useState(""), [k, setK] = useState("semantic"), [id, setId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null), [sure, setSure] = useState(false), [busy, setBusy] = useState(false);
  if (m && m.id !== id) { setId(m.id); setText(m.text); setK(m.kind); setSure(false); setErr(null); }
  const run = async (f: () => Promise<unknown>) => { setBusy(true); setErr(null); try { await f(); onChange(); onClose(); } catch (e) { setErr(msgOf(e)); } setBusy(false); };
  return (
    <Sheet open={!!m} onOpenChange={(o) => { if (!o) { setId(null); onClose(); } }} title="Memory">
      <div className="xsheet-h"><h3>Memory</h3></div>
      <textarea rows={5} aria-label="What it remembers" value={text} onChange={(e) => setText(e.target.value)} style={{ background: "var(--card)", border: 0, borderRadius: "var(--r-md)", fontSize: 16, padding: 14 }} />
      <Chips wrap label="Kind" value={k} onChange={setK} options={KINDS.map((x) => ({ value: x.value, label: x.label, icon: x.icon }))} />
      {m && <p className="xhint" style={{ padding: 0 }}>{m.source === "user" ? "You added this" : "Learned from your chats"} · {ago(m.created_at)}</p>}
      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" disabled={!text.trim() || busy} onClick={() => run(() => api.put("/api/memories/{mid}", { path: { mid: m!.id }, json: { text, kind: k, project: m!.project } }))}>Save</button>
      {sure ? <div className="xbtns"><button className="btn wide" onClick={() => setSure(false)}>Keep it</button><button className="btn wide danger" disabled={busy} onClick={() => run(() => api.delete("/api/memories/{mid}", { path: { mid: m!.id } }))}>Forget</button></div>
        : <button className="btn danger wide" onClick={() => setSure(true)}><Icon n="trash" size={16} />Forget this</button>}
    </Sheet>
  );
}

function AddSheet({ open, onClose, onChange }: { open: boolean; onClose: () => void; onChange: () => void }) {
  const [text, setText] = useState(""), [k, setK] = useState("semantic"), [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const add = async () => { setBusy(true); setErr(null); try { await api.post("/api/memories", { json: { text, kind: k } }); setText(""); onChange(); onClose(); } catch (e) { setErr(msgOf(e)); } setBusy(false); };
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()} title="Remember something">
      <div className="xsheet-h"><h3>Remember something</h3></div>
      <textarea rows={4} autoFocus aria-label="What should it remember?" placeholder="I prefer short answers in the morning" value={text} onChange={(e) => setText(e.target.value)} style={{ background: "var(--card)", border: 0, borderRadius: "var(--r-md)", fontSize: 16, padding: 14 }} />
      <Chips wrap label="Kind" value={k} onChange={setK} options={KINDS.map((x) => ({ value: x.value, label: x.label, icon: x.icon }))} />
      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" disabled={!text.trim() || busy} onClick={add}>Remember</button>
    </Sheet>
  );
}

export default function Memory() {
  const [q, setQ] = useState(""), [tab, setTab] = useState("all");
  const searching = q.trim().length >= 2;
  const all = useGet("/api/memories");
  const hits = useGet("/api/memories", { query: { q: q.trim(), mode: "hybrid" } });
  const [open, setOpen] = useState<S["MemoryOut"] | null>(null), [adding, setAdding] = useState(false), [info, setInfo] = useState<string | null>(null), [err, setErr] = useState<string | null>(null);
  const counts = useMemo(() => { const c: Record<string, number> = {}; (all.data ?? []).forEach((m) => (c[m.kind] = (c[m.kind] ?? 0) + 1)); return c; }, [all.data]);
  const list = (searching ? hits.data : all.data)?.filter((m) => tab === "all" || m.kind === tab) ?? null;
  const fresh = useFresh(all.data?.map((m) => m.id));
  const reload = () => { all.reload(); if (searching) hits.reload(); };
  const tabs = [{ value: "all", label: "All", count: all.data?.length }, ...KINDS.filter((k) => counts[k.value]).map((k) => ({ value: k.value, label: k.label, icon: k.icon, count: counts[k.value] }))];

  return (
    <div className="xpage">
      <div className="xhead"><h1>Memory</h1><button className="btn primary" onClick={() => setAdding(true)}><Icon n="plus" size={16} />Add</button></div>
      <Err msg={err ?? all.error} />
      <div className="xsearch"><Icon n="search" size={18} /><input type="search" aria-label="Search what it remembers" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} />{q && <button className="iconbtn" aria-label="Clear search" onClick={() => setQ("")}><Icon n="x" size={16} /></button>}</div>
      {(all.data?.length ?? 0) > 0 && <Chips label="Kind" value={tab} onChange={setTab} options={tabs} />}
      {list && list.length > 0 && (
        <Group label="Memories">{list.map((m) => { const kd = kind(m.kind); return <Row key={m.id} className={fresh.has(m.id) ? "fresh" : undefined} icon={kd.icon} title={<span className="clamp2">{m.text}</span>} sub={`${kd.label} · ${ago(m.created_at)}`} onClick={() => setOpen(m)} chev />; })}</Group>
      )}
      {list && list.length === 0 && (
        <div className="xempty"><Icon n="brain" size={30} /><span className="xt">{searching ? `Nothing about “${q.trim()}”` : "Nothing remembered yet"}</span>{!searching && <span>Say “remember that…” in a chat, or add something yourself.</span>}</div>
      )}
      <details className="xdisc"><summary><Icon n="sliders" />Search by meaning<Icon n="down" size={18} /></summary>
        <div><p className="xhint" style={{ padding: 0 }}>Needs an embedding model (Settings, Models). Rebuild after you add one.</p>
          <button className="btn" onClick={async () => { try { setErr(null); const r = await api.post("/api/memories/reembed"); setInfo(`${r.embedded} memories indexed`); reload(); } catch (e) { setErr(msgOf(e)); } }}>Rebuild index</button>{info && <span className="xs">{info}</span>}</div></details>
      <MemorySheet m={open} onClose={() => setOpen(null)} onChange={reload} />
      <AddSheet open={adding} onClose={() => setAdding(false)} onChange={reload} />
    </div>
  );
}
