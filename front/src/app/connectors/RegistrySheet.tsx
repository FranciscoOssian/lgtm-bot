"use client";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import Sheet from "@/components/ui/Sheet";
import { ago, api, S } from "@/lib/api";
import { F } from "@/lib/ui";

/** Where the list of connectors comes from: a registry.json at some URL (docs/registry.md). Changing it takes effect at once, no restart. */
export default function RegistrySheet({ open, onClose, onChanged }: { open: boolean; onClose: () => void; onChanged: () => void }) {
  const [cfg, setCfg] = useState<S["RegistryConfig"] | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [done, setDone] = useState(false);
  useEffect(() => {
    if (!open) return;
    setErr(null); setDone(false);
    api.get("/api/config/registry").then((c) => { setCfg(c); setUrl(c.url ?? ""); }).catch((e) => setErr(String(e)));
  }, [open]);

  const save = async (next: string | null) => {
    setBusy(true); setErr(null); setDone(false);
    try { const c = await api.put("/api/config/registry", { json: { url: next } }); setCfg(c); setUrl(c.url ?? ""); setDone(true); onChanged(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    setBusy(false);
  };
  const dot = cfg?.state === "ready" ? "ok" : cfg?.state === "unavailable" ? "err" : "";

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()} title="Registry">
      <form className="stack" style={{ gap: 16 }} onSubmit={(e) => { e.preventDefault(); if (url.trim() && !busy) save(url.trim()); }}>
        <div className="cx-head">
          <span className="xtile" style={{ width: 56, height: 56 }}><Icon n={busy ? "spin" : "layers"} size={26} /></span>
          <div className="grow">
            <h3>{cfg ? (cfg.entries ? `${cfg.entries} connectors` : "No list yet") : "…"}</h3>
            <div className="cx-sub"><span className={"cx-dot " + dot} style={{ display: "inline-block", marginRight: 6 }} />
              {cfg?.state === "unset" ? "No registry URL set" : cfg?.updated_at ? `Updated ${ago(cfg.updated_at)}` : cfg?.state === "loading" ? "Downloading…" : "Not downloaded"}
              {cfg?.source ? ` · ${cfg.source === "ui" ? "set here" : "from .env"}` : ""}</div>
          </div>
        </div>
        <F label="Registry URL" hint="Raw URL of a registry.json, e.g. a GitHub gist's Raw link. It is downloaded now and only kept if it is a valid list.">
          <input inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://gist.githubusercontent.com/…/raw/registry.json" autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        </F>
        {cfg?.detail && !err && <div className="cx-note warn"><Icon n="alert" size={16} /><span>Last download failed ({cfg.detail}). Showing the previous list.</span></div>}
        {err && <div className="banner" role="alert">{err}</div>}
        {done && !err && <div className="cx-note"><Icon n="check" size={16} /><span>Done. The list is in use.</span></div>}
        <button className="btn primary wide" type="submit" disabled={busy || !url.trim()}>{busy ? <><Icon n="spin" size={16} spin /> Downloading…</> : url.trim() && url.trim() === cfg?.url ? "Download again" : "Use this list"}</button>
        {cfg?.source === "ui" && cfg.env_url && <button className="btn wide" type="button" disabled={busy} onClick={() => save(null)}>Go back to the URL in .env</button>}
      </form>
    </Sheet>
  );
}
