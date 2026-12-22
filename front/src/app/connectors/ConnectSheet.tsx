"use client";
import { motion } from "motion/react";
import { useState } from "react";
import Icon from "@/components/Icons";
import Markdown from "@/components/Markdown";
import Segmented from "@/components/ui/Segmented";
import Sheet from "@/components/ui/Sheet";
import { ApiError } from "@/lib/api";
import { callbackUrl } from "@/lib/oauth/signin";
import { F } from "@/lib/ui";
import { Cand, commandLine, emptyLaunch, host, parseEnv, slugify, sourceLabel, Tile } from "./model";

export type Submit = { slug: string; name: string; description: string; launch: Cand["launch"]; env: Record<string, string>; catalogId?: string;
  /** Provider-backed integration (Composio, ...): connect through the provider instead of an MCP server config. */
  provider?: "composio"; providerRef?: string;
  /** Sign-in instead of a direct connect; client = your own OAuth client, for services without dynamic registration. */
  oauth?: { client_id?: string; client_secret?: string } };

const TOOLS_SHOWN = 8;

/** Add (and connect) something. Registry entries show who makes them, what they can do and what they need; "Add your own" asks for a command or URL. */
export default function ConnectSheet({ cand, taken, onClose, onSubmit }: { cand: Cand | null; taken: Set<string>; onClose: () => void; onSubmit: (s: Submit) => Promise<void> }) {
  return <Sheet open={!!cand} onOpenChange={(o) => !o && onClose()} title={cand ? cand.name : "Connect"}>{cand && <Body key={cand.key} cand={cand} taken={taken} onSubmit={onSubmit} />}</Sheet>;
}

/** The registry's shapes: a seal = run by the company itself; a lock = needs a sign-in. */
export function Seal({ size = 16 }: { size?: number }) {
  return <span className="cx-seal" title="Official: run by the company that makes it" role="img" aria-label="Official"><Icon n="seal" size={size} /></span>;
}

function Body({ cand, taken, onSubmit }: { cand: Cand; taken: Set<string>; onSubmit: (s: Submit) => Promise<void> }) {
  const custom = cand.source === "custom", composio = cand.provider === "composio", e = cand.entry;
  const [name, setName] = useState(cand.name);
  const [launch, setLaunch] = useState(cand.launch.command || cand.launch.url || cand.ownUrl ? cand.launch : { ...emptyLaunch });
  const [argv, setArgv] = useState(cand.arg?.value ?? "");
  const [own, setOwn] = useState("");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [envText, setEnvText] = useState("");
  const [allTools, setAllTools] = useState(false);
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const signin = composio || e?.connect.auth === "oauth";
  const [needClient, setNeedClient] = useState(e?.connect.oauth_registration === "client_required");
  const [cid, setCid] = useState(""), [csec, setCsec] = useState(""), [copied, setCopied] = useState(false);
  const http = launch.transport === "http";
  const needs = custom ? [] : cand.launch.env;
  const ownOk = !cand.ownUrl || (() => { try { return own.startsWith("https://") && new RegExp(cand.ownUrl!).test(own.trim()); } catch { return own.startsWith("https://"); } })();
  const ready = !cand.block && (composio ? true : custom ? !!name.trim() && (http ? launch.url.startsWith("http") : !!launch.command.trim())
    : needs.every((k) => vals[k]?.trim()) && (!cand.arg || !!argv.trim()) && ownOk && (!signin || !needClient || !!cid.trim()));

  const go = async (ev: React.FormEvent) => {
    ev.preventDefault(); if (!ready || busy) return;
    setBusy(true); setErr(null);
    try {
      let l = launch;
      if (cand.arg) l = { ...l, args: [...l.args.slice(0, -1), argv.trim()] };
      if (cand.ownUrl) l = { ...l, url: own.trim() };
      const env = custom ? parseEnv(envText) : Object.fromEntries(needs.map((k) => [k, (vals[k] ?? "").trim()]).filter(([, v]) => v));
      await onSubmit({ slug: custom ? slugify(name, taken) : cand.slug, name: name.trim(), description: cand.blurb, launch: l, env, catalogId: cand.catalogId,
        provider: composio ? "composio" : undefined, providerRef: composio ? cand.providerRef : undefined,
        oauth: signin && !composio ? { client_id: needClient ? cid.trim() : undefined, client_secret: needClient ? csec.trim() : undefined } : undefined });
    } catch (x) {
      if (x instanceof ApiError && x.code === "client_required") setNeedClient(true);
      setErr(x instanceof Error ? x.message : String(x)); setBusy(false);
    }
  };

  const tools = e?.tools ?? [], shown = allTools ? tools : tools.slice(0, TOOLS_SHOWN);
  const links = e ? ([["docs", "Docs"], ["support", "Support"], ["privacy", "Privacy"]] as const).filter(([k]) => e.links[k]) : [];
  const official = cand.official ?? e?.official;
  const about = cand.description && cand.description !== cand.blurb ? cand.description : "";

  return (
    <form onSubmit={go} className="stack" style={{ gap: 16 }}>
      <div className="cx-head">
        <span className="cx-tilewrap">
          <Tile name={name || "?"} icon={cand.icon ?? (custom ? "plug" : undefined)} src={cand.iconUrl} lg />
          {official && <motion.span className="cx-tilebadge" initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 500, damping: 22, delay: 0.15 }}><Seal size={18} /></motion.span>}
        </span>
        <div className="grow">
          <h3>{custom ? "Add your own" : cand.name}</h3>
          {!custom && <div className="cx-sub clip">{sourceLabel(cand)}{cand.publisher ? ` · ${cand.publisher}` : ""}{official ? " · Official" : ""}</div>}
          {!custom && <div className="cx-sub cx-clamp">{cand.blurb}</div>}
        </div>
      </div>

      {tools.length > 0 && (
        <div className="cx-chips" aria-label={`${tools.length} tools`}>
          {shown.map((t, i) => <motion.span key={t} className="cx-chip" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 12) * 0.025 }}>{t}</motion.span>)}
          {tools.length > TOOLS_SHOWN && <button type="button" className="cx-chip more" onClick={() => setAllTools(!allTools)}>{allTools ? "Less" : `+${tools.length - TOOLS_SHOWN}`}</button>}
        </div>
      )}

      {custom && <>
        <F label="Name"><input autoFocus value={name} onChange={(ev) => setName(ev.target.value)} placeholder="My server" /></F>
        <Segmented label="Type" fill value={launch.transport} onChange={(t) => setLaunch({ ...launch, transport: t })} options={[{ value: "stdio", label: "Command" }, { value: "http", label: "URL" }]} />
        {http ? <F label="URL"><input inputMode="url" value={launch.url} onChange={(ev) => setLaunch({ ...launch, url: ev.target.value })} placeholder="https://…/mcp" /></F>
          : <><F label="Command"><input value={launch.command} onChange={(ev) => setLaunch({ ...launch, command: ev.target.value })} placeholder="npx" autoCapitalize="none" autoCorrect="off" /></F>
            <F label="Arguments"><input value={launch.args.join(" ")} onChange={(ev) => setLaunch({ ...launch, args: ev.target.value.split(" ").filter(Boolean) })} placeholder="-y some-mcp-server" autoCapitalize="none" autoCorrect="off" /></F></>}
        <F label={http ? "Headers (Name=value per line)" : "Environment (KEY=value per line)"}><textarea rows={3} value={envText} onChange={(ev) => setEnvText(ev.target.value)} autoCapitalize="none" autoCorrect="off" /></F>
      </>}

      {!cand.block && <>
        {cand.ownUrl && <F label="Your server URL" hint={`Your account's own address at ${e?.publisher.name || "the vendor"} (see Docs).`}><input inputMode="url" value={own} onChange={(ev) => setOwn(ev.target.value)} placeholder="https://…" autoCapitalize="none" autoCorrect="off" /></F>}
        {cand.arg && <F label={cand.arg.label} hint={cand.arg.hint}><input value={argv} onChange={(ev) => setArgv(ev.target.value)} autoCapitalize="none" autoCorrect="off" /></F>}
        {needs.map((k) => <F key={k} label={k}><input type="password" autoComplete="off" placeholder={k === "Authorization" ? "Bearer your-token" : undefined} value={vals[k] ?? ""} onChange={(ev) => setVals({ ...vals, [k]: ev.target.value })} /></F>)}
      </>}

      {composio && <div className="cx-note"><Icon n="cloud" size={16} /><span>Composio manages the sign-in and token refresh. Your tools still follow the permissions in Connectors.</span></div>}

      {signin && needClient && !composio && !cand.block && <>
        <div className="cx-note"><Icon n="key" size={16} /><span>{e?.publisher.name || "This service"} doesn&apos;t let apps register themselves. Create an OAuth client there (type: web application), add this address as an allowed redirect URI, then paste its ID and secret.</span></div>
        <div className="cx-copy"><code>{callbackUrl()}</code><button type="button" className="btn sm" onClick={() => { navigator.clipboard?.writeText(callbackUrl()).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => {}); }}>{copied ? <><Icon n="check" size={14} /> Copied</> : <><Icon n="copy" size={14} /> Copy</>}</button></div>
        <F label="Client ID"><input value={cid} onChange={(ev) => setCid(ev.target.value)} autoCapitalize="none" autoCorrect="off" spellCheck={false} /></F>
        <F label="Client secret"><input type="password" autoComplete="off" value={csec} onChange={(ev) => setCsec(ev.target.value)} /></F>
      </>}
      {e?.connect.setup && !(signin && needClient && !composio) && <div className="cx-note"><Icon n="key" size={16} /><span>{e.connect.setup}</span></div>}
      {!composio && e?.connect.made_for && <div className="cx-note warn"><Icon n="alert" size={16} /><span>This address was built for {e.connect.made_for === "claude" ? "Claude" : e.connect.made_for}. It may refuse other apps.</span></div>}
      {custom && <div className="cx-note warn"><Icon n="alert" size={16} /><span>{http ? "It will see whatever the agent sends it. Only add servers you trust." : "A command runs on this machine with your permissions. Only add what you trust."}</span></div>}
      {!composio && e && !e.official && !e.connect.made_for && <div className="cx-note"><Icon n="cloud" size={16} /><span>Run by {host(e.connect.url) || "a third party"}, not by {e.publisher.name || "the vendor"} itself. It sees what the agent sends it.</span></div>}

      {!custom && (about || links.length > 0 || !composio) && <details className="cx-details"><summary>About</summary>
        {about && <div className="cx-about"><Markdown text={about} /></div>}
        {!composio && <><div className="small muted">{http ? "Connects to" : "Runs"}</div><code>{cand.ownUrl && !own ? "your own URL" : commandLine(cand.ownUrl ? { ...launch, url: own } : cand.arg ? { ...launch, args: [...launch.args.slice(0, -1), argv] } : launch)}</code></>}
        {links.length > 0 && <div className="cx-links">{links.map(([k, label]) => <a key={k} href={e!.links[k]!} target="_blank" rel="noopener noreferrer">{label}<Icon n="out" size={13} /></a>)}</div>}
      </details>}

      {err && <div className="banner" role="alert">{err}</div>}
      {cand.block
        ? <div className="cx-blocked" role="note"><Icon n="lock" size={18} /><span>{cand.block}</span></div>
        : <button className="btn primary wide" type="submit" disabled={!ready || busy}>{busy ? <><Icon n="spin" size={16} spin /> {signin ? "Opening sign-in…" : "Connecting…"}</> : composio ? <><Icon n="lock" size={16} /> Sign in with Composio</> : signin ? <><Icon n="lock" size={16} /> Sign in with {e?.publisher.name || cand.name}</> : "Connect"}</button>}
      {busy && !signin && !composio && <div className="cx-sub center" aria-live="polite">The first run can take a minute while packages download.</div>}
      {signin && !busy && <div className="cx-sub center">{composio ? "You'll sign in on Composio's page and come back here." : `You'll sign in on ${e?.publisher.name || "the service"}'s own page and come back here.`}</div>}
    </form>
  );
}
