"use client";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import Icon from "@/components/Icons";
import Chips from "@/components/ui/Chips";
import { Group, Row, Section } from "@/components/ui/List";
import Tile from "@/components/ui/Tile";
import { ago, api, S } from "@/lib/api";
import { Err, useGet } from "@/lib/ui";
import ConnectSheet, { Submit } from "./ConnectSheet";
import ServerSheet, { ServerActions } from "./ServerSheet";
import { CAT_ICON, Cand, emptyLaunch, fromCatalog, fromRegistry, toolsLabel } from "./model";

const customCand = (name = ""): Cand => ({ key: "custom", name, blurb: "", source: "custom", slug: "", launch: { ...emptyLaunch } });
const has = (q: string, ...xs: (string | null | undefined)[]) => xs.some((x) => x?.toLowerCase().includes(q));
const fade = { initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.22, ease: [0.16, 1, 0.3, 1] as const } };

function Cards({ items, onPick }: { items: Cand[]; onPick: (c: Cand) => void }) {
  return (
    <div className="xcards">{items.map((c) => (
      <motion.button key={c.key} className="xcard" whileTap={{ scale: 0.98 }} onClick={() => onPick(c)} aria-label={`Add ${c.name}`}>
        <Tile icon={c.icon} label={c.name} />
        <span className="plus" aria-hidden><Icon n="plus" size={16} /></span>
        <span><span className="xt">{c.name}</span><span className="xs clamp">{c.blurb}</span></span>
      </motion.button>))}
    </div>
  );
}

/** One community result. Two small shapes carry the trust signals: cloud = runs at the publisher (it sees what you send); terminal = runs code on this machine. */
function CommunityRow({ c, onPick }: { c: Cand; onPick: (c: Cand) => void }) {
  const m = c.meta!;
  return <Row src={c.iconUrl} mono={c.name} title={c.name} sub={`${m.publisher}${m.updated ? " · " + ago(m.updated) : ""}`} sub2={c.blurb} onClick={() => onPick(c)}
    right={<span className="xtile" style={{ width: 32, height: 32, background: "transparent", color: m.hosted ? "var(--muted)" : "var(--link)" }} title={m.hosted ? "Hosted by the publisher" : "Runs code on this machine"} role="img" aria-label={m.hosted ? "Hosted by the publisher" : "Runs code on this machine"}><Icon n={m.hosted ? "cloud" : "term"} size={18} /></span>} />;
}

export default function Connectors() {
  const cat = useGet("/api/mcp/catalog"), srv = useGet("/api/mcp/servers", undefined, 8000);
  const [q, setQ] = useState(""), [tab, setTab] = useState("Popular");
  const [adding, setAdding] = useState<Cand | null>(null), [openId, setOpenId] = useState<string | null>(null);
  const [reg, setReg] = useState<S["RegistrySearch"] | null>(null), [retry, setRetry] = useState(0);
  const query = q.trim().toLowerCase(), searching = query.length >= 2;

  // Community registry: a local snapshot on the back-end. No query = the most recently updated servers (for browsing).
  useEffect(() => {
    let dead = false;
    const t = setTimeout(() => {
      api.get("/api/mcp/registry-search", { query: { q: searching ? q.trim() : "" } })
        .then((r) => { if (!dead) setReg(r); if (!dead && r.state === "loading") setTimeout(() => !dead && setRetry((n) => n + 1), 2500); })
        .catch(() => { if (!dead) setReg({ state: "unavailable", detail: "Couldn't reach the back-end", total: 0, items: [] }); });
    }, searching ? 250 : 0);
    return () => { dead = true; clearTimeout(t); };
  }, [q, searching, retry]); // eslint-disable-line react-hooks/exhaustive-deps

  const servers = srv.data ?? [];
  const taken = useMemo(() => new Set(servers.map((s) => s.slug)), [servers]);
  const entries = (cat.data?.entries ?? []).filter((e) => e.auth === "none" || e.auth === "api_key");   // OAuth-only entries can't be connected yet: not shown
  const cands = useMemo(() => entries.map(fromCatalog), [cat.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const installed = new Set<string>(servers.flatMap((s) => (s.catalog_id ? [s.catalog_id] : [])));
  const free = cands.filter((c) => !installed.has(c.catalogId ?? ""));
  const iconOf = (s: S["McpServerOut"]) => cands.find((c) => c.catalogId === s.catalog_id)?.icon;
  const cats = useMemo(() => { const m = new Map<string, number>(); free.forEach((c) => c.category && m.set(c.category, (m.get(c.category) ?? 0) + 1)); return [...m].sort((a, b) => b[1] - a[1]); }, [free]);
  const popular = (cat.data?.popular ?? []).map((id) => free.find((c) => c.catalogId === id)).filter((c): c is Cand => !!c);

  const connected = servers.filter((s) => !searching || has(query, s.name, s.description));
  const found = free.filter((c) => searching && has(query, c.name, c.blurb, c.category));
  const community = (reg?.items ?? []).filter((r) => !taken.has(r.name)).map((r) => fromRegistry(r, taken));
  const open = servers.find((s) => s.id === openId) ?? null;
  const tabs = [{ value: "Popular", label: "Popular", icon: "star" }, ...cats.map(([c, n]) => ({ value: c, label: c, icon: CAT_ICON[c], count: n })), { value: "Community", label: "Community", icon: "layers" }];
  const regNote = reg?.state === "unavailable" && !community.length
    ? <div className="xnote"><Icon n="alert" size={16} /><span style={{ flex: 1 }}>The community list isn&apos;t reachable{reg.detail ? ` (${reg.detail})` : ""}. Your own list still works.</span><button className="btn sm" onClick={() => setRetry((n) => n + 1)}>Retry</button></div> : null;
  const regLoading = reg?.state === "loading" && !community.length;

  const submit = async (s: Submit) => {
    const http = s.launch.transport === "http";
    const created = await api.post("/api/mcp/servers", { json: { slug: s.slug, name: s.name, description: s.description.slice(0, 300), transport: s.launch.transport, command: http ? null : s.launch.command, args: http ? [] : s.launch.args, url: http ? s.launch.url : null, env: s.env, catalog_id: s.catalogId ?? null } as S["McpIn"] });
    const r = await api.post("/api/mcp/servers/{mid}/connect", { path: { mid: created.id } });
    if (r.status === "error") { await api.delete("/api/mcp/servers/{mid}", { path: { mid: created.id } }).catch(() => {}); throw new Error(r.last_error ?? "Couldn't connect"); }
    setAdding(null); setQ(""); srv.reload(); cat.reload();
  };
  const actions: ServerActions = {
    connect: async (s) => { const r = await api.post("/api/mcp/servers/{mid}/connect", { path: { mid: s.id } }); srv.reload(); if (r.status === "error") throw new Error(r.last_error ?? "Couldn't connect"); },
    disconnect: async (s) => { await api.post("/api/mcp/servers/{mid}/disconnect", { path: { mid: s.id } }); srv.reload(); },
    remove: async (s) => { await api.delete("/api/mcp/servers/{mid}", { path: { mid: s.id } }); srv.reload(); cat.reload(); },
    policy: async (s, tool, v) => { const p = { ...s.tool_policy }; if (v) p[tool] = v; else delete p[tool]; await api.patch("/api/mcp/servers/{mid}", { path: { mid: s.id }, json: { tool_policy: p } }); srv.reload(); },
  };

  return (
    <div className="xpage">
      <div className="xhead"><h1>Connectors</h1></div>
      <Err msg={srv.error ?? cat.error} />
      <div className="xsearch">
        <Icon n="search" size={18} />
        <input type="search" role="searchbox" aria-label="Search apps and tools" placeholder="Search apps and tools" value={q} onChange={(e) => setQ(e.target.value)} autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        {q && <button className="iconbtn" aria-label="Clear search" onClick={() => setQ("")}><Icon n="x" size={16} /></button>}
      </div>

      {connected.length > 0 && (
        <Section title={searching ? "Yours" : "Connected"}>
          <Group>
            <AnimatePresence initial={false}>
              {connected.map((s) => (
                <motion.div key={s.id} layout="position" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
                  <Row icon={iconOf(s) ?? "plug"} mono={s.name} title={s.name} dot={s.status === "connected" ? "ok" : s.status === "error" ? "err" : undefined}
                    sub={s.status === "connected" ? toolsLabel(s.tools.length) : s.status === "error" ? "Couldn't connect" : "Off"} onClick={() => setOpenId(s.id)} chev />
                </motion.div>))}
            </AnimatePresence>
          </Group>
        </Section>
      )}

      <AnimatePresence mode="wait" initial={false}>
        {!searching ? (
          <motion.div key={"b" + tab} {...fade} className="xsec" style={{ gap: 14 }}>
            <Chips label="Browse by category" value={tab} onChange={setTab} options={tabs} />
            {tab === "Community" ? <>
              {regNote}
              {regLoading && <div className="xempty"><Icon n="spin" spin /><span>Loading the community list…</span></div>}
              {community.length > 0 && <><Group>{community.map((c) => <CommunityRow key={c.key} c={c} onPick={setAdding} />)}</Group><p className="xhint">Recently updated. Not reviewed: search by name to find a specific one.</p></>}
            </> : <>
              {!cat.data ? <div className="xempty"><Icon n="spin" spin /></div> : <Cards items={tab === "Popular" ? popular : free.filter((c) => c.category === tab)} onPick={setAdding} />}
              {cat.data && tab === "Popular" && popular.length === 0 && <div className="xempty"><Icon n="check" size={26} /><span className="xt">You have the popular ones</span><span>Browse a category above.</span></div>}
            </>}
          </motion.div>
        ) : (
          <motion.div key="s" {...fade} className="xsec" style={{ gap: 18 }}>
            {found.length > 0 && <Section title="Suggested"><Cards items={found} onPick={setAdding} /></Section>}
            {(community.length > 0 || regLoading || regNote) && (
              <Section title="Community" right={<span className="xs">Not reviewed</span>}>
                {regNote}
                {regLoading && <div className="xempty"><Icon n="spin" spin /></div>}
                {community.length > 0 && <Group>{community.map((c) => <CommunityRow key={c.key} c={c} onPick={setAdding} />)}</Group>}
              </Section>
            )}
            {!found.length && !connected.length && !community.length && !regLoading && !regNote && (
              <div className="xempty"><span className="xt">No matches for “{q.trim()}”</span><button className="btn" onClick={() => setAdding(customCand(q.trim()))}>Add it yourself</button></div>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      <Group><Row icon="plus" title="Add your own" sub="A command or a URL" onClick={() => setAdding(customCand())} chev /></Group>
      <ConnectSheet cand={adding} taken={taken} onClose={() => setAdding(null)} onSubmit={submit} />
      <ServerSheet server={open} icon={open ? iconOf(open) : undefined} actions={actions} onClose={() => setOpenId(null)} />
    </div>
  );
}
