"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, S } from "@/lib/api";
import { Tooltip } from "radix-ui";
import Icon from "./Icons";
import NotifySheet from "./NotifySheet";
import AgentDots from "./ui/AgentDots";
import { useConfirm } from "./ui/Confirm";

/** Five destinations, the same on desktop (sidebar) and mobile (tab bar). Notifications are a bell, not a place; Settings is a footer/gear. */
const NAV: [string, string, string][] = [["/", "Home", "home"], ["/chat", "Chat", "chat"], ["/tasks", "Tasks", "clock"], ["/memory", "Memory", "brain"], ["/connectors", "Connectors", "plug"]];

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [convs, setConvs] = useState<S["ConversationOut"][]>([]);
  const [home, setHome] = useState<S["HomeOut"] | null>(null);
  const [open, setOpen] = useState(false);
  const [bell, setBell] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState("light");
  const [name, setName] = useState("Agent");
  const [ask, confirmNode] = useConfirm();

  const load = useCallback(() => {
    if (document.hidden) return;
    api.get("/api/conversations").then(setConvs).catch(() => {});
    api.get("/api/home").then(setHome).catch(() => {});
    api.get("/api/config/agent").then((a) => setName(a.name || "Agent")).catch(() => {});
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load, path]);
  useEffect(() => { setTheme(document.documentElement.dataset.theme ?? "light"); }, []);
  useEffect(() => { setOpen(false); }, [path]);
  useEffect(() => {
    const h = () => load(), o = () => setOpen(true), b = () => setBell(true);
    window.addEventListener("convs-changed", h); window.addEventListener("open-drawer", o); window.addEventListener("open-bell", b);
    return () => { window.removeEventListener("convs-changed", h); window.removeEventListener("open-drawer", o); window.removeEventListener("open-bell", b); };
  }, [load]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  const status = !home ? "idle" : home.paused ? "paused" : home.pending_approvals ? "waiting" : home.running.length ? "working" : "idle";
  const label = { idle: "Idle", paused: "Paused", waiting: "Waiting for you", working: `Working${home?.running[0]?.title ? " · " + home.running[0].title : ""}` }[status];
  const badge = (home?.pending_approvals ?? 0) + (home?.unread ?? 0);
  const inChat = path === "/chat" || path.startsWith("/c/");
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));

  const toggleTheme = () => { const t = theme === "dark" ? "light" : "dark"; setTheme(t); document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch { /* private mode */ } };
  const togglePause = async () => { await api.put("/api/config/agent", { json: { paused: !home?.paused, name: name === "Agent" ? "" : name } }); load(); };
  const del = async (c: S["ConversationOut"]) => {
    if (!(await ask({ title: `Delete “${c.title}”?`, body: "The channel and its messages are removed. This can’t be undone.", action: "Delete" }))) return;
    await api.delete("/api/conversations/{cid}", { path: { cid: c.id } }); load();
    if (path === `/c/${c.id}`) router.push("/");
  };

  return (
    <Tooltip.Provider>
    <div className="app">
      <div className={"scrim" + (open ? " on" : "")} onClick={() => setOpen(false)} />
      <aside className={"side" + (open ? " open" : "") + (collapsed ? " collapsed" : "")} aria-label="Navigation">
        <div className="agent">
          <AgentDots size={36} state={status} />
          <div className="grow"><b className="clip">{name}</b><span className="clip" style={{ display: "block" }}>{label}</span></div>
          <button className="iconbtn xbell" title="Notifications" aria-label={badge ? `Notifications, ${badge} new` : "Notifications"} onClick={() => setBell(true)}><Icon n="bell" />{badge > 0 && <em>{badge}</em>}</button>
          <button className="iconbtn desktop-only" title="Hide sidebar" aria-label="Hide sidebar" onClick={() => { setCollapsed(true); setOpen(false); }}><Icon n="side" /></button>
        </div>
        {NAV.map(([h, l, i]) => <Link key={h} href={h} className={"navlink" + (active(h) ? " active" : "")}><Icon n={i} />{l}</Link>)}
        <div className="sect">Channels<button className="iconbtn" style={{ width: 32, height: 32 }} title="New channel" aria-label="New channel" onClick={() => router.push("/c/new")}><Icon n="plus" size={16} /></button></div>
        <div className="convs">
          {convs.map((c) => (
            <div key={c.id} className={"conv" + (path === `/c/${c.id}` ? " active" : "")}>
              <Link href={`/c/${c.id}`} className="clip"># {c.title}</Link>
              <button className="x" title="Delete" aria-label={`Delete ${c.title}`} onClick={() => del(c)}><Icon n="x" size={14} /></button>
            </div>
          ))}
          {convs.length === 0 && <div className="muted small pad">One channel per topic: “Job search”, “Finances”…</div>}
        </div>
        <div className="sidefoot">
          <Link href="/settings" className={"navlink grow" + (active("/settings") ? " active" : "")} style={{ minHeight: 40 }}><Icon n="gear" />Settings</Link>
          <button className="iconbtn" title={home?.paused ? "Resume the agent" : "Pause the agent"} aria-label={home?.paused ? "Resume the agent" : "Pause the agent"} aria-pressed={!!home?.paused} onClick={togglePause}><Icon n={home?.paused ? "play" : "pause"} /></button>
          <button className="iconbtn" title="Switch theme" aria-label="Switch theme" onClick={toggleTheme}><Icon n={theme === "dark" ? "sun" : "moon"} /></button>
        </div>
      </aside>
      {collapsed && <button className="floatbtn" onClick={() => setCollapsed(false)} title="Show sidebar" aria-label="Show sidebar"><Icon n="side" /></button>}
      <main className={"main" + (inChat ? " nobar" : "")}>{children}</main>
      {!inChat && (
        <nav className="tabbar" aria-label="Main">
          {NAV.map(([h, l, i]) => <Link key={h} href={h} className={active(h) ? "active" : ""}><Icon n={i} size={22} />{l}</Link>)}
        </nav>
      )}
      <NotifySheet open={bell} onOpenChange={setBell} onChange={load} />
      {confirmNode}
    </div>
    </Tooltip.Provider>
  );
}
