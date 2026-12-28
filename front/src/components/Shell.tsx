"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, S } from "@/lib/api";
import { useAppState } from "@/lib/app-state";
import { useTheme, type ThemePref } from "@/lib/theme";
import { Tooltip } from "radix-ui";
import Icon from "./Icons";
import NotifySheet from "./NotifySheet";
import WorkspaceMenu from "./WorkspaceMenu";
import AgentPanel from "./agents/AgentPanel";
import AgentTree, { agentsOf, AgentToggle } from "./agents/AgentTree";
import Flights from "./agents/Flights";
import { useAgents } from "@/lib/agents";
import AgentDots from "./ui/AgentDots";
import { useConfirm } from "./ui/Confirm";

/** Five destinations, the same on desktop (sidebar) and mobile (tab bar). Notifications are a bell, not a place; Settings is a footer/gear. */
const NAV: [string, string, string][] = [["/", "Home", "home"], ["/chat", "Chat", "chat"], ["/tasks", "Tasks", "clock"], ["/memory", "Memory", "brain"], ["/connectors", "Connectors", "plug"]];

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { home, convs, agent, reloadHome, reloadConvs, reloadAgent } = useAppState();
  const [open, setOpen] = useState(false);
  const [bell, setBell] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const { pref, setPref } = useTheme();
  const name = agent?.name || "Agent";
  const [ask, confirmNode] = useConfirm();
  const { agents, mainId } = useAgents();
  // a drawer is open for the chat you are looking at, closed (faces stacked) for the others, unless you chose otherwise
  const [drawers, setDrawers] = useState<Record<string, boolean>>({});

  useEffect(() => { setOpen(false); }, [path]);
  useEffect(() => {
    const o = () => setOpen(true), b = () => setBell(true);
    const x = () => setOpen(false);
    window.addEventListener("open-drawer", o); window.addEventListener("open-bell", b); window.addEventListener("close-drawer", x);
    return () => { window.removeEventListener("open-drawer", o); window.removeEventListener("open-bell", b); window.removeEventListener("close-drawer", x); };
  }, []);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  const status = !home ? "idle" : home.paused ? "paused" : home.pending_approvals ? "waiting" : home.running.length ? "working" : "idle";
  const label = { idle: "Idle", paused: "Paused", waiting: "Waiting for you", working: `Working${home?.running[0]?.title ? " · " + home.running[0].title : ""}` }[status];
  const badge = (home?.pending_approvals ?? 0) + (home?.unread ?? 0);
  const drawerOpen = (root: string, here: boolean) => drawers[root] ?? here;
  const toggle = (root: string, here: boolean) => setDrawers((d) => ({ ...d, [root]: !drawerOpen(root, here) }));
  const inChat = path === "/chat" || path.startsWith("/c/");
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));

  const THEME_NEXT: Record<ThemePref, ThemePref> = { light: "dark", dark: "system", system: "light" };
  const THEME_LABEL: Record<ThemePref, string> = { light: "Light", dark: "Dark", system: "System" };
  const nextTheme = THEME_NEXT[pref];
  const themeHint = `Theme: ${THEME_LABEL[pref]}. Switch to ${THEME_LABEL[nextTheme]}`;
  const togglePause = async () => { await api.put("/api/config/agent", { json: { paused: !home?.paused, name: name === "Agent" ? "" : name } }); await Promise.all([reloadHome(), reloadAgent()]); };
  const del = async (c: S["ConversationOut"]) => {
    if (!(await ask({ title: `Delete “${c.title}”?`, body: "The channel and its messages are removed. This can’t be undone.", action: "Delete" }))) return;
    await api.delete("/api/conversations/{cid}", { path: { cid: c.id } }); await Promise.all([reloadConvs(), reloadHome()]);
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
        {NAV.map(([h, l, i]) => h === "/chat" && mainId ? (
          // the main thread has its own drawer
          <div key={h} className="xhome">
            <div className="row" style={{ gap: 0 }} data-agent-home={mainId}>
              <Link href={h} className={"navlink grow" + (active(h) ? " active" : "")}><Icon n={i} />{l}</Link>
              <AgentToggle root={mainId} open={drawerOpen(mainId, active(h))} onToggle={() => toggle(mainId, active(h))} />
            </div>
            <AgentTree root={mainId} open={drawerOpen(mainId, active(h))} />
          </div>
        ) : <Link key={h} href={h} className={"navlink" + (active(h) ? " active" : "")}><Icon n={i} />{l}</Link>)}
        <div className="sect">Channels<button className="iconbtn" style={{ width: 32, height: 32 }} title="New channel" aria-label="New channel" onClick={() => router.push("/c/new")}><Icon n="plus" size={16} /></button></div>
        <div className="convs">
          {convs.map((c) => {
            const here = path === `/c/${c.id}`, busy = agentsOf(agents, c.id).length > 0;
            return (
              <div key={c.id}>
                <div className={"conv" + (here ? " active" : "") + (busy ? " busy" : "")} data-agent-home={c.id}>
                  <Link href={`/c/${c.id}`} className="clip"># {c.title}</Link>
                  <button className="x" title="Delete" aria-label={`Delete ${c.title}`} onClick={() => del(c)}><Icon n="x" size={14} /></button>
                  <AgentToggle root={c.id} open={drawerOpen(c.id, here)} onToggle={() => toggle(c.id, here)} />
                </div>
                <AgentTree root={c.id} open={drawerOpen(c.id, here)} />
              </div>
            );
          })}
          {convs.length === 0 && <div className="muted small pad">One channel per topic: “Job search”, “Finances”…</div>}
        </div>
        <WorkspaceMenu primary className="wsrow" />
        <div className="sidefoot">
          <Link href="/settings" className={"navlink grow" + (active("/settings") ? " active" : "")} style={{ minHeight: 40 }}><Icon n="gear" />Settings</Link>
          <button className="iconbtn" title={home?.paused ? "Resume the agent" : "Pause the agent"} aria-label={home?.paused ? "Resume the agent" : "Pause the agent"} aria-pressed={!!home?.paused} onClick={togglePause}><Icon n={home?.paused ? "play" : "pause"} /></button>
          <button className="iconbtn" title={themeHint} aria-label={themeHint} onClick={() => setPref(nextTheme)}><Icon n={pref === "dark" ? "moon" : pref === "light" ? "sun" : "laptop"} /></button>
        </div>
      </aside>
      {collapsed && <button className="floatbtn" data-drawer-opener onClick={() => setCollapsed(false)} title="Show sidebar" aria-label="Show sidebar"><Icon n="side" /></button>}
      <main className={"main" + (inChat ? " nobar" : "")}>{children}</main>
      <AgentPanel />
      <Flights />
      {!inChat && (
        <nav className="tabbar" aria-label="Main">
          {NAV.map(([h, l, i]) => <Link key={h} href={h} className={active(h) ? "active" : ""}><Icon n={i} size={22} />{l}</Link>)}
        </nav>
      )}
      <NotifySheet open={bell} onOpenChange={setBell} onChange={() => { reloadHome(); reloadConvs(); }} />
      {confirmNode}
    </div>
    </Tooltip.Provider>
  );
}
