"use client";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import Icon from "@/components/Icons";
import Chips from "@/components/ui/Chips";
import { Group, Row, Section } from "@/components/ui/List";
import Tile from "@/components/ui/Tile";
import { api, S } from "@/lib/api";
import { callbackUrl, queueComposioPending, signIn } from "@/lib/oauth/signin";
import { addConnector } from "./actions";
import { Err, useGet } from "@/lib/ui";
import ConnectSheet, { Seal, Submit } from "./ConnectSheet";
import RegistrySheet from "./RegistrySheet";
import ServerSheet, { ServerActions } from "./ServerSheet";
import { CAT_ICON, Cand, Entry, emptyLaunch, fromEntry, fromIntegration, providerLabel, toolsLabel } from "./model";

const customCand = (name = ""): Cand => ({ key: "custom", name, blurb: "", source: "custom", slug: "", launch: { ...emptyLaunch } });
const has = (q: string, ...xs: (string | null | undefined)[]) => xs.some((x) => x?.toLowerCase().includes(q));
const fade = { initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.22, ease: [0.16, 1, 0.3, 1] as const } };
const SHOW = 120;

/** Cards, image first: the app's icon carries the most, then two shapes (seal = official, lock = needs a sign-in), then the words. */
function Cards({ items, onPick }: { items: Cand[]; onPick: (c: Cand) => void }) {
  return (
    <div className="xcards">{items.map((c, i) => (
      <motion.button key={c.key} className="xcard" whileTap={{ scale: 0.98 }} onClick={() => onPick(c)} aria-label={`Add ${c.name}`}
        initial={{ opacity: 0, y: 10, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ delay: Math.min(i, 16) * 0.025, duration: 0.3, ease: [0.16, 1, 0.3, 1] }}>
        <span className="cx-tilewrap"><Tile icon={c.icon} src={c.iconUrl} label={c.name} />{c.entry?.official && <span className="cx-tilebadge"><Seal size={14} /></span>}</span>
        <span className="plus" aria-hidden><Icon n={c.block ? "lock" : "plus"} size={16} /></span>
        <span><span className="xt">{c.name}</span><span className="xs clamp">{c.provider === "composio" ? "Composio · " : ""}{c.blurb}</span></span>
      </motion.button>))}
    </div>
  );
}

export default function Connectors() {
  const srv = useGet("/api/mcp/servers", undefined, 20000);
  const [q, setQ] = useState(""), [tab, setTab] = useState("popular");
  const [adding, setAdding] = useState<Cand | null>(null), [openId, setOpenId] = useState<string | null>(null), [regOpen, setRegOpen] = useState(false);
  const [reg, setReg] = useState<S["RegistryList"] | null>(null), [retry, setRetry] = useState(0), [loading, setLoading] = useState(true);
  const [seen, setSeen] = useState<Record<string, Entry>>({});
  const [comp, setComp] = useState<S["IntegrationItem"][]>([]), [compProviders, setCompProviders] = useState<S["IntegrationProviderOut"][]>([]), [compCategories, setCompCategories] = useState<S["RegistryCategory"][]>([]), [compLoading, setCompLoading] = useState(false);
  const query = q.trim().toLowerCase(), searching = query.length >= 2;
  const category = !searching && tab !== "popular" ? tab : undefined;

  useEffect(() => {
    let dead = false;
    setLoading(true);
    const t = setTimeout(() => {
      api.get("/api/mcp/registry", { query: { q: searching ? q.trim() : "", category, limit: SHOW } })
        .then((r) => {
          if (dead) return;
          setReg(r); setLoading(false);
          setSeen((m) => { const n = { ...m }; [...r.items, ...(r.popular ?? [])].forEach((e) => { n[e.id] = e; }); return n; });
          if (r.state === "loading") setTimeout(() => !dead && setRetry((x) => x + 1), 2500);
        })
        .catch(() => { if (!dead) { setReg({ state: "unavailable", detail: "Couldn't reach the back-end", total: 0, categories: [], popular: [], items: [] }); setLoading(false); } });
    }, searching ? 250 : 0);
    return () => { dead = true; clearTimeout(t); };
  }, [q, searching, category, retry]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let dead = false;
    setCompLoading(true);
    const t = setTimeout(() => {
      api.get("/api/integrations/search", { query: { q: q.trim(), provider: "composio", category, limit: SHOW } })
        .then((r) => { if (dead) return; setComp(r.items); setCompCategories(r.categories ?? []); setCompProviders(r.providers); setCompLoading(false); })
        .catch(() => { if (!dead) { setComp([]); setCompLoading(false); } });
    }, searching ? 300 : 0);
    return () => { dead = true; clearTimeout(t); };
  }, [q, searching, category]); // eslint-disable-line react-hooks/exhaustive-deps

  const servers = srv.data ?? [];
  const taken = useMemo(() => new Set(servers.map((s) => s.slug)), [servers]);
  const installed = new Set<string>(servers.flatMap((s) => (s.provider !== "composio" && s.catalog_id ? [s.catalog_id] : [])));
  const toCands = (xs: Entry[]) => xs.filter((e) => !installed.has(e.id)).map((e) => fromEntry(e, taken));
  const items = toCands(reg?.items ?? []), popular = toCands(reg?.popular ?? []);
  const compCands = comp.filter((it) => it.installed !== "connected").flatMap((it) => {
    const opt = (it.providers ?? []).find((p) => p.connection_provider === "composio") ?? it.providers?.[0];
    return opt ? [fromIntegration(it, opt, taken)] : [];
  });
  const compConfigured = compProviders.some((p) => p.id === "composio" && p.configured);
  const showComp = (searching || !!category) && compConfigured && (compLoading || compCands.length > 0);
  const iconOf = (s: S["McpServerOut"]) => (s.catalog_id ? seen[s.catalog_id] : undefined);
  const connected = servers.filter((s) => !searching || has(query, s.name, s.description));
  const open = servers.find((s) => s.id === openId) ?? null;
  const catMap = new Map<string, { id: string; label: string; count: number; icon: string }>();
  for (const c of reg?.categories ?? []) catMap.set(c.id, { id: c.id, label: c.label, count: c.count, icon: CAT_ICON[c.id] ?? "layers" });
  for (const c of compCategories) {
    const prev = catMap.get(c.id);
    if (prev) prev.count += c.count;
    else catMap.set(c.id, { id: c.id, label: c.label, count: c.count, icon: CAT_ICON[c.id] ?? "layers" });
  }
  const tabs = [{ value: "popular", label: "Popular", icon: "star" }, ...Array.from(catMap.values()).map((c) => ({ value: c.id, label: c.label, icon: c.icon, count: c.count }))];
  const shown = tab === "popular" && !searching ? (popular.length ? popular : items) : items;
  const more = (reg?.total ?? 0) > SHOW ? <p className="xhint">Showing {SHOW} of {reg!.total}. Search to narrow it down.</p> : null;

  const status = !reg || (loading && !reg.items.length) ? <div className="xempty"><Icon n="spin" spin /></div>
    : reg.state === "unset" ? <div className="xempty"><Icon n="layers" size={26} /><span className="xt">No connector list yet</span><span>Paste the URL of a registry.json to browse connectors.</span><button className="btn" onClick={() => setRegOpen(true)}>Set registry URL</button></div>
    : reg.state === "unavailable" && !reg.items.length ? <div className="xnote"><Icon n="alert" size={16} /><span style={{ flex: 1 }}>The connector list isn&apos;t reachable{reg.detail ? ` (${reg.detail})` : ""}.</span><button className="btn sm" onClick={() => setRetry((n) => n + 1)}>Retry</button><button className="btn sm" onClick={() => setRegOpen(true)}>Change</button></div>
    : reg.state === "loading" && !reg.items.length ? <div className="xempty"><Icon n="spin" spin /><span>Downloading the connector list…</span></div> : null;

  const submit = async (s: Submit) => {
    if (!(await addConnector(s))) return;   // null = leaving for the service's sign-in page
    setAdding(null); setQ(""); srv.reload(); setRetry((n) => n + 1);
  };
  const startComposioSignIn = async (s: S["McpServerOut"]) => {
    const r = await api.post("/api/integrations/connect", { json: { provider: "composio", provider_ref: s.catalog_id ?? s.integration_key ?? "", redirect_uri: callbackUrl(), name: s.name, description: s.description } });
    if (r.status === "error" || !r.redirect_url) throw new Error(r.error ?? "Couldn't start sign-in");
    queueComposioPending({ pending_id: r.pending_id ?? "", connection_id: r.connection?.id, name: s.name, back: window.location.pathname });
    window.location.assign(r.redirect_url);
  };
  const actions: ServerActions = {
    connect: async (s) => { const r = await api.post("/api/mcp/servers/{mid}/connect", { path: { mid: s.id } }); srv.reload(); if (r.status === "error") throw new Error(r.last_error ?? "Couldn't connect"); },
    signin: async (s) => { if (s.provider === "composio") await startComposioSignIn(s); else await signIn(s); },
    disconnect: async (s) => { await api.post("/api/mcp/servers/{mid}/disconnect", { path: { mid: s.id } }); srv.reload(); },
    remove: async (s) => { await api.delete("/api/mcp/servers/{mid}", { path: { mid: s.id } }); srv.reload(); setRetry((n) => n + 1); },
    policy: async (s, tool, v) => { const p = { ...s.tool_policy }; if (v) p[tool] = v; else delete p[tool]; await api.patch("/api/mcp/servers/{mid}", { path: { mid: s.id }, json: { tool_policy: p } }); srv.reload(); },
  };

  return (
    <div className="xpage">
      <div className="xhead"><h1>Connectors</h1><button className="btn sm" onClick={() => setRegOpen(true)} aria-label="Connector list source"><Icon n="layers" size={16} /> Registry</button></div>
      <Err msg={srv.error} />
      <div className="xsearch">
        <Icon n="search" size={18} />
        <input type="search" role="searchbox" aria-label="Search apps and tools" placeholder="Search apps and tools" value={q} onChange={(e) => setQ(e.target.value)} autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        {q && <button className="iconbtn" aria-label="Clear search" onClick={() => setQ("")}><Icon n="x" size={16} /></button>}
      </div>

      {connected.length > 0 && (
        <Section title={searching ? "Yours" : "Connected"}>
          <Group>
            <AnimatePresence initial={false}>
              {connected.map((s) => { const e = iconOf(s); const n = s.tools_count || s.tools.length; return (
                <motion.div key={s.id} layout="position" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
                  <Row icon={e ? CAT_ICON[e.category] : s.provider === "composio" ? "cloud" : "plug"} src={e?.icon} mono={s.name} title={s.name} dot={s.status === "connected" ? "ok" : s.status === "error" ? "err" : undefined}
                    sub={s.status === "connected" ? `${s.provider === "composio" ? "Composio · " : ""}${toolsLabel(n)}` : s.signin === "needed" ? "Needs sign-in" : s.status === "error" ? "Couldn't connect" : "Off"} onClick={() => setOpenId(s.id)} chev />
                </motion.div>); })}
            </AnimatePresence>
          </Group>
        </Section>
      )}

      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={searching ? "s" : "b" + tab} {...fade} className="xsec" style={{ gap: 14 }}>
          {!searching && reg?.state !== "unset" && <Chips label="Browse by category" value={tab} onChange={setTab} options={tabs} />}
          {status ?? (shown.length > 0 ? <><Cards items={shown} onPick={setAdding} />{more}</>
            : searching ? (showComp ? null : <div className="xempty"><span className="xt">No matches for “{q.trim()}”</span><button className="btn" onClick={() => setAdding(customCand(q.trim()))}>Add it yourself</button></div>)
            : category ? (showComp ? null : <div className="xempty"><span className="xt">No matches in this category</span></div>)
            : <div className="xempty"><Icon n="check" size={26} /><span className="xt">You have all of these</span></div>)}
          {showComp && (
            <Section title="Composio">
              {compLoading && !compCands.length ? <div className="xempty"><Icon n="spin" spin /></div> : <Cards items={compCands} onPick={setAdding} />}
            </Section>
          )}
        </motion.div>
      </AnimatePresence>

      <Group><Row icon="plus" title="Add your own" sub="A command or a URL" onClick={() => setAdding(customCand())} chev /></Group>
      <ConnectSheet cand={adding} taken={taken} onClose={() => setAdding(null)} onSubmit={submit} />
      <ServerSheet server={open} icon={open && iconOf(open) ? CAT_ICON[iconOf(open)!.category] : open?.provider === "composio" ? "cloud" : undefined} actions={actions} onClose={() => setOpenId(null)} />
      <RegistrySheet open={regOpen} onClose={() => setRegOpen(false)} onChanged={() => setRetry((n) => n + 1)} />
    </div>
  );
}
