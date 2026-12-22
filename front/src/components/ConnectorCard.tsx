"use client";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import Tile from "@/components/ui/Tile";
import { addConnector } from "@/app/connectors/actions";
import ConnectSheet, { Seal, Submit } from "@/app/connectors/ConnectSheet";
import { Cand, fromEntry, fromIntegration, providerLabel } from "@/app/connectors/model";
import { api, S } from "@/lib/api";

/** suggest_connector's result, when it showed a card: provider:ref pairs for every provider option. */
export function cardIds(result?: string | null): string[] {
  try {
    const j = JSON.parse(result ?? "");
    if (!Array.isArray(j.card)) return [];
    const refs: string[] = [];
    for (const c of j.card.slice(0, 3)) {
      const opts = Array.isArray(c.providers) && c.providers.length ? c.providers : [{ provider: c.provider ?? "json", provider_ref: c.provider_ref ?? c.id }];
      for (const o of opts) {
        if (o?.provider && o?.provider_ref) refs.push(`${o.provider}:${o.provider_ref}`);
      }
    }
    return refs.slice(0, 8);
  } catch { return []; }
}

type Row = { key: string; item: S["IntegrationItem"]; opt: S["IntegrationOptionOut"] };

/** In the chat: the app the agent needs, with its Connect / Sign-in button. Connecting here never leaves the conversation for long:
 * a sign-in comes back to this chat and tells the agent to carry on. The same integration may be offered by more than one provider. */
export default function ConnectorCard({ ids, onConnected }: { ids: string[]; onConnected: (name: string) => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [entries, setEntries] = useState<Record<string, S["RegistryEntry"]>>({});
  const [servers, setServers] = useState<S["McpServerOut"][]>([]);
  const [open, setOpen] = useState<Cand | null>(null), [done, setDone] = useState<string | null>(null);
  useEffect(() => {
    let dead = false;
    api.get("/api/integrations/resolve", { query: { refs: ids.join(",") } }).then((r) => {
      if (dead) return;
      const rs: Row[] = [];
      for (const item of r.items) {
        for (const opt of item.providers ?? []) rs.push({ key: `${opt.provider}:${opt.provider_ref}`, item, opt });
      }
      setRows(rs);
      const jsonIds = rs.filter((x) => x.opt.provider === "json").map((x) => x.opt.provider_ref);
      if (jsonIds.length) {
        api.get("/api/mcp/registry", { query: { ids: jsonIds.join(",") } })
          .then((rr) => { if (!dead) setEntries(Object.fromEntries(rr.items.map((e) => [e.id, e]))); })
          .catch(() => {});
      }
    }).catch(() => { if (!dead) setRows([]); });
    api.get("/api/mcp/servers").then((r) => { if (!dead) setServers(r); }).catch(() => {});
    return () => { dead = true; };
  }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!rows?.length) return null;
  const taken = new Set(servers.map((s) => s.slug));
  const submit = async (s: Submit) => {
    const r = await addConnector(s, `Connected ${s.name}. Go on.`);
    if (!r) return;                                   // off to the sign-in page; the chat resumes when it comes back
    setOpen(null);
    setDone(s.provider === "composio" ? `composio:${s.providerRef}` : `json:${s.catalogId}`);
    onConnected(s.name);
  };
  const visible = rows.filter(({ opt }) => opt.provider !== "json" || entries[opt.provider_ref]);

  return (
    <motion.div className="xconn" initial={{ opacity: 0, y: 8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}>
      {visible.map(({ key, item, opt }, i) => {
        const entry = opt.provider === "json" ? entries[opt.provider_ref] : undefined;
        const c = entry ? fromEntry(entry, taken) : fromIntegration(item, opt, taken);
        const connected = opt.installed === "connected" || item.installed === "connected" || entry?.installed === "connected" || done === key;
        const label = providerLabel(opt.provider);
        return (
          <motion.div key={key} className="xconn-row" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.08 + i * 0.06 }}>
            <span className="cx-tilewrap"><Tile src={entry?.icon ?? opt.icon ?? item.icon} icon={c.icon} label={item.name} />{(entry?.official || opt.official) && <span className="cx-tilebadge"><Seal size={14} /></span>}</span>
            <span className="xmain"><span className="xt clip">{item.name}</span><span className="xs clip">{label ? `${label} · ` : ""}{c.blurb || item.tagline || item.publisher}</span></span>
            <AnimatePresence mode="popLayout" initial={false}>
              {connected
                ? <motion.span key="ok" className="xconn-ok" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}><Icon n="check" size={16} /> Connected</motion.span>
                : <motion.button key="go" className="btn sm primary" onClick={() => setOpen(c)} disabled={!!c.block} aria-label={`Connect ${item.name}${label ? ` with ${label}` : ""}`}>
                    {opt.auth_kind === "oauth" || opt.auth_kind === "composio_link" ? <><Icon n="lock" size={14} /> Sign in</> : "Connect"}</motion.button>}
            </AnimatePresence>
          </motion.div>);
      })}
      <ConnectSheet cand={open} taken={taken} onClose={() => setOpen(null)} onSubmit={submit} />
    </motion.div>
  );
}
