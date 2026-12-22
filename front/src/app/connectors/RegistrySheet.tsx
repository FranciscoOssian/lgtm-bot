"use client";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import Sheet from "@/components/ui/Sheet";
import { ago, api, S } from "@/lib/api";
import { F } from "@/lib/ui";

/** The JSON registries the Connectors screen browses (docs/registry.md). Several URLs can be kept; each is validated and cached. */
export default function RegistrySheet({ open, onClose, onChanged }: { open: boolean; onClose: () => void; onChanged: () => void }) {
  const [cfg, setCfg] = useState<S["RegistryConfig"] | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setErr(null);
    api.get("/api/config/registry").then(setCfg).catch((e) => setErr(String(e)));
  }, [open]);

  const save = async (urls: string[] | null) => {
    setBusy(true); setErr(null);
    try {
      const c = await api.put("/api/config/registry", { json: { urls } });
      setCfg(c); onChanged();
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    setBusy(false);
  };
  const sources = cfg?.sources ?? [];
  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    const u = url.trim();
    if (!u || busy) return;
    const urls = [...sources.map((s) => s.url).filter(Boolean), u];
    await save(urls);
    setUrl("");
  };
  const remove = (u: string) => save(sources.map((s) => s.url).filter((x) => x && x !== u));
  const dot = (state?: string) => (state === "ready" ? "ok" : state === "unavailable" ? "err" : "");

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()} title="Registries">
      <div className="stack" style={{ gap: 16 }}>
        <div className="cx-head">
          <span className="xtile" style={{ width: 56, height: 56 }}><Icon n={busy ? "spin" : "layers"} size={26} /></span>
          <div className="grow">
            <h3>{cfg ? (cfg.entries ? `${cfg.entries} connectors` : "No list yet") : "…"}</h3>
            <div className="cx-sub"><span className={"cx-dot " + dot(cfg?.state)} style={{ display: "inline-block", marginRight: 6 }} />
              {cfg?.state === "unset" ? "No registry URL set" : cfg?.updated_at ? `Updated ${ago(cfg.updated_at)}` : cfg?.state === "loading" ? "Downloading…" : "Not downloaded"}</div>
          </div>
        </div>

        {sources.length > 0 && (
          <div className="cx-list">
            {sources.map((s, i) => (
              <div key={`${s.url}:${i}`} className="cx-row" style={{ cursor: "default" }}>
                <span className={"cx-dot " + dot(s.state)} />
                <div className="grow">
                  <div className="cx-name" style={{ overflowWrap: "anywhere" }}>{s.url}</div>
                  <div className="cx-sub" style={{ overflowWrap: "anywhere" }}>
                    {s.source === "env" ? "from .env" : "saved here"} · {s.entries} connectors
                    {s.updated_at ? ` · ${ago(s.updated_at)}` : s.state === "loading" ? " · downloading…" : ""}
                    {s.detail ? ` · ${s.detail}` : ""}
                  </div>
                </div>
                <button type="button" className="iconbtn" aria-label={`Remove ${s.url}`} disabled={busy} onClick={() => remove(s.url)}><Icon n="x" size={16} /></button>
              </div>
            ))}
          </div>
        )}
        {sources.length === 0 && <div className="cx-empty"><span>Add the raw URL of a registry.json to browse connectors.</span></div>}

        <form className="stack" style={{ gap: 12 }} onSubmit={add}>
          <F label="Add registry URL" hint="Raw URL of a registry.json, e.g. a GitHub gist's Raw link. It is downloaded now and only kept if it is a valid list.">
            <input inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://gist.githubusercontent.com/…/raw/registry.json" autoCapitalize="none" autoCorrect="off" spellCheck={false} />
          </F>
          {cfg?.detail && !err && <div className="cx-note warn"><Icon n="alert" size={16} /><span>Last download failed ({cfg.detail}). Showing the previous lists.</span></div>}
          {err && <div className="banner" role="alert">{err}</div>}
          <button className="btn primary wide" type="submit" disabled={busy || !url.trim()}>{busy ? <><Icon n="spin" size={16} spin /> Downloading…</> : "Add registry"}</button>
        </form>
        {cfg?.env_url && sources.some((s) => s.url !== cfg.env_url) && (
          <button className="btn wide" type="button" disabled={busy} onClick={() => save(null)}>Use only the URL in .env</button>
        )}
      </div>
    </Sheet>
  );
}
