"use client";
import { useState } from "react";
import Icon from "@/components/Icons";
import Segmented from "@/components/ui/Segmented";
import Sheet from "@/components/ui/Sheet";
import { F } from "@/lib/ui";
import { Cand, commandLine, emptyLaunch, parseEnv, slugify, Tile } from "./model";

export type Submit = { slug: string; name: string; description: string; launch: Cand["launch"]; env: Record<string, string>; catalogId?: string };

const NOTE: Record<Cand["source"], { warn: boolean; text: (http: boolean) => string }> = {
  catalog: { warn: false, text: () => "From our starting list. Check the source before you trust it." },
  registry: { warn: true, text: (http) => (http ? "Community server, not reviewed. It will see whatever the agent sends it." : "Community server, not reviewed. It runs code from the internet on this machine, with your permissions.") },
  custom: { warn: true, text: (http) => (http ? "It will see whatever the agent sends it. Only add servers you trust." : "A command runs on this machine with your permissions. Only add what you trust.") },
};

/** Add (and connect) something. One panel for all three origins; the only thing that differs is what has to be filled in. */
export default function ConnectSheet({ cand, taken, onClose, onSubmit }: { cand: Cand | null; taken: Set<string>; onClose: () => void; onSubmit: (s: Submit) => Promise<void> }) {
  return <Sheet open={!!cand} onOpenChange={(o) => !o && onClose()} title={cand ? `Connect ${cand.name}` : "Connect"}>{cand && <Body key={cand.key} cand={cand} taken={taken} onSubmit={onSubmit} />}</Sheet>;
}

function Body({ cand, taken, onSubmit }: { cand: Cand; taken: Set<string>; onSubmit: (s: Submit) => Promise<void> }) {
  const custom = cand.source === "custom";
  const [name, setName] = useState(cand.name);
  const [launch, setLaunch] = useState(cand.launch.command || cand.launch.url ? cand.launch : { ...emptyLaunch });
  const [argv, setArgv] = useState(cand.arg?.value ?? "");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [envText, setEnvText] = useState("");
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const http = launch.transport === "http";
  const needs = !custom ? cand.launch.env : [];
  const required = cand.source === "catalog";     // registry servers declare optional variables too; only our own list requires them
  const ready = custom ? !!name.trim() && (http ? launch.url.startsWith("http") : !!launch.command.trim()) : (!required || needs.every((k) => vals[k]?.trim())) && (!cand.arg || !!argv.trim());
  const note = NOTE[cand.source];

  const go = async (e: React.FormEvent) => {
    e.preventDefault(); if (!ready || busy) return;
    setBusy(true); setErr(null);
    try {
      let l = launch;
      if (cand.arg) l = { ...launch, args: [...launch.args.slice(0, -1), argv.trim()] };
      const env = custom ? parseEnv(envText) : Object.fromEntries(needs.map((k) => [k, (vals[k] ?? "").trim()]).filter(([, v]) => v));
      const slug = custom ? slugify(name, taken) : cand.slug;
      await onSubmit({ slug, name: name.trim(), description: cand.blurb, launch: l, env, catalogId: cand.catalogId });
    } catch (x) { setErr(x instanceof Error ? x.message : String(x)); setBusy(false); }
  };

  return (
    <form onSubmit={go} className="stack" style={{ gap: 16 }}>
      <div className="cx-head">
        <Tile name={name || "?"} icon={cand.icon ?? (custom ? "plug" : undefined)} src={cand.iconUrl} lg />
        <div className="grow"><h3>{custom ? "Add your own" : cand.name}</h3>{!custom && <div className="cx-sub cx-clamp">{cand.blurb}</div>}{cand.meta && <div className="cx-sub clip">{cand.meta.publisher} · {cand.meta.hosted ? "Hosted by the publisher" : "Runs on this machine"}</div>}</div>
      </div>

      {custom && <>
        <F label="Name"><input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="My server" /></F>
        <Segmented label="Type" fill value={launch.transport} onChange={(t) => setLaunch({ ...launch, transport: t })} options={[{ value: "stdio", label: "Command" }, { value: "http", label: "URL" }]} />
        {http ? <F label="URL"><input inputMode="url" value={launch.url} onChange={(e) => setLaunch({ ...launch, url: e.target.value })} placeholder="https://…/mcp" /></F>
          : <><F label="Command"><input value={launch.command} onChange={(e) => setLaunch({ ...launch, command: e.target.value })} placeholder="npx" autoCapitalize="none" autoCorrect="off" /></F>
            <F label="Arguments"><input value={launch.args.join(" ")} onChange={(e) => setLaunch({ ...launch, args: e.target.value.split(" ").filter(Boolean) })} placeholder="-y some-mcp-server" autoCapitalize="none" autoCorrect="off" /></F></>}
        <F label={http ? "Headers (Name=value per line)" : "Environment (KEY=value per line)"}><textarea rows={3} value={envText} onChange={(e) => setEnvText(e.target.value)} autoCapitalize="none" autoCorrect="off" /></F>
      </>}

      {cand.arg && <F label={cand.arg.label} hint={cand.arg.hint}><input value={argv} onChange={(e) => setArgv(e.target.value)} autoCapitalize="none" autoCorrect="off" /></F>}
      {needs.map((k) => <F key={k} label={k}><input type="password" autoComplete="off" placeholder={k === "Authorization" ? "Bearer your-token" : undefined} value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></F>)}

      <div className={"cx-note" + (note.warn ? " warn" : "")}><Icon n={note.warn ? "alert" : "pkg"} size={16} /><span>{note.text(http)}</span></div>

      {!custom && <details className="cx-details"><summary>Details</summary>
        <div className="small muted">{http ? "Connects to" : "Runs"}</div><code>{commandLine(cand.arg ? { ...launch, args: [...launch.args.slice(0, -1), argv] } : launch)}</code>
        {cand.repo && <div className="small muted" style={{ marginTop: 8 }}>Source: {cand.repo.startsWith("https://") ? <a href={cand.repo} target="_blank" rel="noopener noreferrer">{cand.repo.replace("https://", "")}</a> : cand.repo}</div>}
      </details>}

      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" type="submit" disabled={!ready || busy}>{busy ? <><Icon n="spin" size={16} spin /> Connecting…</> : "Connect"}</button>
      {busy && <div className="cx-sub center" aria-live="polite">The first run can take a minute while packages download.</div>}
    </form>
  );
}
