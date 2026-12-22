"use client";
import { useState } from "react";
import Icon from "@/components/Icons";
import Sheet from "@/components/ui/Sheet";
import type { S } from "@/lib/api";
import { CAT_ICON, serverSourceLabel, Tile, toolsLabel } from "./model";

type Policy = "allow" | "ask" | "deny";
export type ServerActions = { connect: (s: S["McpServerOut"]) => Promise<void>; signin: (s: S["McpServerOut"]) => Promise<void>; disconnect: (s: S["McpServerOut"]) => Promise<void>; remove: (s: S["McpServerOut"]) => Promise<void>; policy: (s: S["McpServerOut"], tool: string, v: Policy | "") => Promise<void> };

const status = (s: S["McpServerOut"]) => (s.status === "connected" ? toolsLabel(s.tools_count || s.tools.length) : s.signin === "needed" ? "Needs sign-in" : s.status === "error" ? "Couldn't connect" : "Off");

/** A connected thing: what it is, whether it works, and the few things you can do to it. */
export default function ServerSheet({ server, actions, onClose }: { server: S["McpServerOut"] | null; actions: ServerActions; onClose: () => void }) {
  const [busy, setBusy] = useState(false), [sure, setSure] = useState(false), [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<void>, close = false) => { setBusy(true); setErr(null); try { await fn(); if (close) onClose(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } setBusy(false); };
  const s = server;
  const icon = s ? (s.category ? CAT_ICON[s.category] : s.provider === "composio" ? "cloud" : "plug") : undefined;
  return (
    <Sheet open={!!s} onOpenChange={(o) => { if (!o) { setSure(false); setErr(null); onClose(); } }} title={s ? s.name : "Connector"}>
      {s && <>
        <div className="cx-head">
          <Tile name={s.name} icon={icon} src={s.icon} lg />
          <div className="grow"><h3>{s.name}</h3>
            <div className="cx-sub row" style={{ gap: 6 }}><span className={"cx-dot " + (s.status === "connected" ? "ok" : s.status === "error" ? "err" : "")} />{serverSourceLabel(s)} · {status(s)}</div></div>
        </div>
        {s.status === "error" && s.last_error && <div className="banner" role="alert">{s.last_error.slice(0, 280)}</div>}
        {err && <div className="banner" role="alert">{err}</div>}

        <div className="row">
          {s.signin === "needed" || (s.status === "error" && s.signin !== "none")
            ? <button className="btn primary grow" disabled={busy} onClick={() => run(() => actions.signin(s))}>{busy ? <><Icon n="spin" size={16} spin /> Opening sign-in…</> : <><Icon n="lock" size={16} /> Sign in again</>}</button>
            : s.status === "connected"
            ? <><button className="btn grow" disabled={busy} onClick={() => run(() => actions.connect(s))}>{busy ? <Icon n="spin" size={16} spin /> : <Icon n="retry" size={16} />} Refresh tools</button>
              <button className="btn grow" disabled={busy} onClick={() => run(() => actions.disconnect(s))}>Turn off</button></>
            : <button className="btn primary grow" disabled={busy} onClick={() => run(() => actions.connect(s))}>{busy ? <><Icon n="spin" size={16} spin /> Connecting…</> : s.status === "error" ? "Try again" : "Turn on"}</button>}
        </div>

        {s.tools.length > 0 && <details className="cx-details"><summary>Permissions per tool</summary>
          <div className="small muted" style={{ margin: "4px 0 6px" }}>Default: read-only tools run on their own, the rest ask you first.</div>
          {s.tools.map((t) => (
            <div key={t.name} className="cx-tool">
              <div className="grow" style={{ minWidth: 0 }}><div className="clip"><b>{t.name}</b></div><div className="cx-sub clip">{t.readonly ? "Read-only" : t.description}</div></div>
              <select className="sel" aria-label={`Permission for ${t.name}`} value={s.tool_policy?.[t.name] ?? ""} onChange={(e) => run(() => actions.policy(s, t.name, e.target.value as Policy | ""))}>
                <option value="">Default</option><option value="allow">Always allow</option><option value="ask">Always ask</option><option value="deny">Never</option>
              </select>
            </div>))}
        </details>}

        <details className="cx-details"><summary>Details</summary>
          {s.provider === "composio" ? <><div className="small muted">Connected via</div><code>Composio · {s.integration_key ?? s.name}</code></> : <><div className="small muted">{s.transport === "http" ? "Connects to" : "Runs"}</div><code>{s.transport === "http" ? s.url : [s.command, ...s.args].join(" ")}</code></>}
        </details>

        {!sure
          ? <button className="btn ghost wide" onClick={() => setSure(true)}>Remove</button>
          : <div className="row"><button className="btn grow" onClick={() => setSure(false)}>Keep</button><button className="btn danger grow" disabled={busy} onClick={() => run(() => actions.remove(s), true)}>Remove {s.name}</button></div>}
      </>}
    </Sheet>
  );
}
