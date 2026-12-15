"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, S } from "@/lib/api";
import { Tooltip } from "radix-ui";
import Icon from "./Icons";
import AgentDots from "./ui/AgentDots";

const NAV: [string, string, string][] = [["/", "Home", "home"], ["/chat", "Main thread", "chat"], ["/inbox", "Inbox", "inbox"], ["/scheduled", "Scheduled", "clock"]];
const MORE: [string, string, string][] = [["/connectors", "Connectors", "plug"], ["/memory", "Memory", "brain"], ["/activity", "Activity", "pulse"], ["/usage", "Usage", "coin"], ["/settings", "Settings", "gear"]];
const TABS: [string, string, string][] = [["/", "Home", "home"], ["/chat", "Main", "chat"], ["/inbox", "Inbox", "inbox"], ["/scheduled", "Scheduled", "clock"]];

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [convs, setConvs] = useState<S["ConversationOut"][]>([]);
  const [home, setHome] = useState<S["HomeOut"] | null>(null);
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState("light");
  const [name, setName] = useState("Agent");

  const load = useCallback(() => {
    if (document.hidden) return;
    api.get("/api/conversations").then(setConvs).catch(() => {});
    api.get("/api/home").then(setHome).catch(() => {});
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load, path]);
  useEffect(() => { api.get("/api/config/agent").then((a) => a.name && setName(a.name)).catch(() => {}); setTheme(document.documentElement.dataset.theme ?? "light"); }, []);
  useEffect(() => { setOpen(false); }, [path]);
  useEffect(() => {
    const h = () => load(), o = () => setOpen(true);
    window.addEventListener("convs-changed", h); window.addEventListener("open-drawer", o);
    return () => { window.removeEventListener("convs-changed", h); window.removeEventListener("open-drawer", o); };
  }, [load]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  const status = !home ? "idle" : home.paused ? "paused" : home.pending_approvals ? "waiting" : home.running.length ? "working" : "idle";
  const label = { idle: "Idle", paused: "Paused", waiting: "Waiting for you", working: `Working${home?.running[0]?.title ? " · " + home.running[0].title : ""}` }[status];
  const inboxBadge = (home?.pending_approvals ?? 0) + (home?.unread ?? 0);
  const inChat = path === "/chat" || path.startsWith("/c/");
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));

  const toggleTheme = () => { const t = theme === "dark" ? "light" : "dark"; setTheme(t); document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch { /* private mode */ } };
  const togglePause = async () => { await api.put("/api/config/agent", { json: { paused: !home?.paused, name: name === "Agent" ? "" : name } }); load(); };
  const del = async (id: string) => {
    if (!confirm("Delete this channel?")) return;
    await api.delete("/api/conversations/{cid}", { path: { cid: id } }); load();
    if (path === `/c/${id}`) router.push("/");
  };
  const link = (h: string, l: string, ic: string) => (
    <Link key={h} href={h} className={"navlink" + (active(h) ? " active" : "")}><Icon n={ic} />{l}{h === "/inbox" && inboxBadge > 0 && <span className="badge">{inboxBadge}</span>}</Link>
  );

  return (
    <Tooltip.Provider>
    <div className="app">
      <div className={"scrim" + (open ? " on" : "")} onClick={() => setOpen(false)} />
      <aside className={"side" + (open ? " open" : "") + (collapsed ? " collapsed" : "")} aria-label="Navigation">
        <div className="agent">
          <AgentDots size={36} state={status === "waiting" ? "waiting" : status === "working" ? "working" : status === "paused" ? "paused" : "idle"} />
          <div className="grow"><b className="clip">{name}</b><span className="clip" style={{ display: "block" }}>{label}</span></div>
          <button className="iconbtn" title="Hide sidebar" aria-label="Hide sidebar" onClick={() => { setCollapsed(true); setOpen(false); }}><Icon n="side" /></button>
        </div>
        {NAV.map(([h, l, i]) => link(h, l, i))}
        <div className="sect">Channels<button className="iconbtn" style={{ width: 32, height: 32 }} title="New channel" aria-label="New channel" onClick={() => router.push("/c/new")}><Icon n="plus" size={16} /></button></div>
        <div className="convs">
          {convs.map((c) => (
            <div key={c.id} className={"conv" + (path === `/c/${c.id}` ? " active" : "")}>
              <Link href={`/c/${c.id}`} className="clip"># {c.title}</Link>
              <button className="x" title="Delete" aria-label={`Delete ${c.title}`} onClick={() => del(c.id)}><Icon n="x" size={14} /></button>
            </div>
          ))}
          {convs.length === 0 && <div className="muted small pad">Channels keep one topic each: “Job search”, “Finances”, “Side project”…</div>}
        </div>
        <div style={{ borderTop: "1px solid var(--line)", paddingTop: 6 }}>{MORE.map(([h, l, i]) => link(h, l, i))}</div>
        <div className="sidefoot">
          <button className="btn sm grow" onClick={togglePause} title="Pause stops all scheduled and background work"><Icon n={home?.paused ? "play" : "pause"} size={15} />{home?.paused ? "Resume agent" : "Pause agent"}</button>
          <button className="iconbtn" title="Switch theme" aria-label="Switch theme" onClick={toggleTheme}><Icon n={theme === "dark" ? "sun" : "moon"} /></button>
        </div>
      </aside>
      {collapsed && <button className="floatbtn" onClick={() => setCollapsed(false)} title="Show sidebar" aria-label="Show sidebar"><Icon n="side" /></button>}
      <main className={"main" + (inChat ? " nobar" : "")}>{children}</main>
      {!inChat && (
        <nav className="tabbar" aria-label="Main">
          {TABS.map(([h, l, i]) => <Link key={h} href={h} className={active(h) ? "active" : ""}><Icon n={i} size={22} />{l}{h === "/inbox" && inboxBadge > 0 && <span className="badge">{inboxBadge}</span>}</Link>)}
          <button onClick={() => setOpen(true)} aria-label="More"><Icon n="more" size={22} />More</button>
        </nav>
      )}
    </div>
    </Tooltip.Provider>
  );
}
