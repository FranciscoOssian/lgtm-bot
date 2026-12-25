"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, type S } from "./api";

/** Background agents, shared by the sidebar drawers, the chat trail, the flights and the read-only panel.
 *  One polling source. An agent that finishes stays for a moment (so you see it end) and then leaves the drawer. */
export type Agent = S["AgentOut"];
export type LiveAgent = Agent & { toldNow: number; askedNow: number; endedAt: number };

const FAST_MS = 1500, SLOW_MS = 5000, LINGER_MS = 3500;

type Known = { shape: number; status: Agent["status"]; title: string; root_id: string };
type Value = {
  agents: LiveAgent[];
  known: Record<string, Known>;            // every agent seen this session, finished ones included (trail mascots)
  flying: ReadonlySet<string>;             // new arrivals whose mascot is still in the air
  landed: (id: string) => void;
  openId: string | null;
  open: (id: string | null) => void;
  mainId: string | null;
  refresh: () => void;
  learn: (id: string) => void;
};

const Ctx = createContext<Value | null>(null);
export const useAgents = () => { const v = useContext(Ctx); if (!v) throw new Error("useAgents must be used inside AgentsProvider"); return v; };
export const agentsChanged = () => window.dispatchEvent(new Event("agents-changed"));

export function AgentsProvider({ children }: { children: React.ReactNode }) {
  const [agents, setAgents] = useState<LiveAgent[]>([]);
  const [known, setKnown] = useState<Record<string, Known>>({});
  const [flying, setFlying] = useState<ReadonlySet<string>>(new Set());
  const [openId, setOpenId] = useState<string | null>(null);
  const [mainId, setMainId] = useState<string | null>(null);
  const live = useRef(new Map<string, LiveAgent>());
  const gone = useRef(new Set<string>());
  const first = useRef(true);
  const busy = useRef(false), again = useRef(false);
  const asked = useRef(new Set<string>());

  const publish = useCallback(() => {
    const now = Date.now(), all = [...live.current.values()];
    // a finished agent leaves once it had its moment and nobody below it is still on screen
    const keeps = (a: LiveAgent): boolean => !a.endedAt || now - a.endedAt < LINGER_MS || all.some((c) => c.parent_id === a.id && keeps(c));
    for (const a of all) if (!keeps(a)) { live.current.delete(a.id); gone.current.add(a.id); }
    setAgents([...live.current.values()].sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id)));
  }, []);

  const apply = useCallback((rows: Agent[]) => {
    const now = Date.now(), seen = new Set(rows.map((r) => r.id)), arrivals: string[] = [], ended: string[] = [];
    for (const r of rows) {
      const prev = live.current.get(r.id);
      if (r.status === "running") gone.current.delete(r.id);
      else if (gone.current.has(r.id) || (!prev && first.current)) { gone.current.add(r.id); continue; } // it ended before we looked
      const endedAt = r.status === "running" ? 0 : prev?.endedAt || now;
      if (prev && !prev.endedAt && endedAt) ended.push(r.root_id);
      if (!prev && !first.current) arrivals.push(r.id);
      live.current.set(r.id, {
        ...r, endedAt,
        toldNow: prev && r.told_at && r.told_at !== prev.told_at ? now : prev?.toldNow ?? 0,
        askedNow: prev && r.asked_at && r.asked_at !== prev.asked_at ? now : prev?.askedNow ?? 0,
      });
    }
    for (const id of live.current.keys()) if (!seen.has(id) && !live.current.get(id)!.endedAt) live.current.delete(id);
    first.current = false;
    if (arrivals.length) setFlying((f) => new Set([...f, ...arrivals]));
    if (rows.length) setKnown((k) => ({ ...k, ...Object.fromEntries(rows.map((r) => [r.id, { shape: r.shape, status: r.status, title: r.title, root_id: r.root_id }])) }));
    publish();
    for (const root of new Set(ended)) window.dispatchEvent(new CustomEvent("agent-finished", { detail: root }));
  }, [publish]);

  const load = useCallback(async () => {
    if (busy.current) { again.current = true; return; }
    busy.current = true;
    try { do { again.current = false; apply(await api.get("/api/agents")); } while (again.current); }
    catch { /* offline or an older back-end: the drawers simply stay empty */ }
    busy.current = false;
  }, [apply]);

  const active = agents.length > 0;
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) { load(); publish(); } }, active ? FAST_MS : SLOW_MS);
    const now = () => load();
    window.addEventListener("agents-changed", now);
    document.addEventListener("visibilitychange", now);
    return () => { clearInterval(t); window.removeEventListener("agents-changed", now); document.removeEventListener("visibilitychange", now); };
  }, [load, publish, active]);

  useEffect(() => { api.get("/api/main").then((m) => setMainId(m.id)).catch(() => {}); }, []);

  const landed = useCallback((id: string) => setFlying((f) => { if (!f.has(id)) return f; const n = new Set(f); n.delete(id); return n; }), []);
  // a trail can name an agent that left long ago (page reload): fetch its face once
  const learn = useCallback((id: string) => {
    if (asked.current.has(id)) return;
    asked.current.add(id);
    api.get("/api/agents/{agent_id}", { path: { agent_id: id } }).then((a) => setKnown((k) => ({ ...k, [id]: { shape: a.shape, status: a.status, title: a.title, root_id: a.root_id } }))).catch(() => {});
  }, []);

  const value = useMemo(() => ({ agents, known, flying, landed, openId, open: setOpenId, mainId, refresh: load, learn }), [agents, known, flying, landed, openId, mainId, load, learn]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
