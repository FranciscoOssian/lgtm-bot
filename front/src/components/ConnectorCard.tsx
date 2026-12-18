"use client";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import Tile from "@/components/ui/Tile";
import { addConnector } from "@/app/connectors/actions";
import ConnectSheet, { Seal, Submit } from "@/app/connectors/ConnectSheet";
import { Cand, fromEntry } from "@/app/connectors/model";
import { api, S } from "@/lib/api";

/** suggest_connector's result, when it showed a card. */
export function cardIds(result?: string | null): string[] {
  try { const j = JSON.parse(result ?? ""); return Array.isArray(j.card) ? j.card.map((c: { id: string }) => String(c.id)).slice(0, 3) : []; } catch { return []; }
}

/** In the chat: the app the agent needs, with its Connect / Sign-in button. Connecting here never leaves the conversation for long:
 * a sign-in comes back to this chat and tells the agent to carry on. */
export default function ConnectorCard({ ids, onConnected }: { ids: string[]; onConnected: (name: string) => void }) {
  const [entries, setEntries] = useState<S["RegistryEntry"][] | null>(null);
  const [servers, setServers] = useState<S["McpServerOut"][]>([]);
  const [open, setOpen] = useState<Cand | null>(null), [done, setDone] = useState<string | null>(null);
  useEffect(() => {
    api.get("/api/mcp/registry", { query: { ids: ids.join(",") } }).then((r) => setEntries(r.items)).catch(() => setEntries([]));
    api.get("/api/mcp/servers").then(setServers).catch(() => {});
  }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!entries?.length) return null;
  const taken = new Set(servers.map((s) => s.slug));
  const submit = async (s: Submit) => {
    const r = await addConnector(s, `Connected ${s.name}. Go on.`);
    if (!r) return;                                   // off to the sign-in page; the chat resumes when it comes back
    setOpen(null); setDone(s.catalogId ?? null); onConnected(s.name);
  };

  return (
    <motion.div className="xconn" initial={{ opacity: 0, y: 8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}>
      {entries.map((e, i) => {
        const c = fromEntry(e, taken), connected = e.installed === "connected" || done === e.id;
        return (
          <motion.div key={e.id} className="xconn-row" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.08 + i * 0.06 }}>
            <span className="cx-tilewrap"><Tile src={e.icon} icon={c.icon} label={e.name} />{e.official && <span className="cx-tilebadge"><Seal size={14} /></span>}</span>
            <span className="xmain"><span className="xt clip">{e.name}</span><span className="xs clip">{e.tagline || e.publisher.name}</span></span>
            <AnimatePresence mode="popLayout" initial={false}>
              {connected
                ? <motion.span key="ok" className="xconn-ok" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}><Icon n="check" size={16} /> Connected</motion.span>
                : <motion.button key="go" className="btn sm primary" onClick={() => setOpen(c)} disabled={!!c.block} aria-label={`Connect ${e.name}`}>
                    {e.connect.auth === "oauth" ? <><Icon n="lock" size={14} /> Sign in</> : "Connect"}</motion.button>}
            </AnimatePresence>
          </motion.div>);
      })}
      <ConnectSheet cand={open} taken={taken} onClose={() => setOpen(null)} onSubmit={submit} />
    </motion.div>
  );
}
