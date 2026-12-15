"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Icon from "@/components/Icons";
import AgentDots from "@/components/ui/AgentDots";
import Markdown from "@/components/Markdown";
import { ago, api, S, tz } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";

const greet = () => { const h = new Date().getHours(); return h < 5 ? "Still up?" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
const when = (iso: string) => new Date(iso).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });

export default function Home() {
  const router = useRouter();
  const { data: h, reload } = useGet("/api/home", undefined, 4000);
  const { data: appr, reload: reloadAppr } = useGet("/api/approvals", undefined, 4000);
  const { data: models } = useGet("/api/models");
  const [text, setText] = useState("");
  const [hour, setHour] = useState("08:30");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [now, setNow] = useState("");
  useEffect(() => { setNow(greet()); }, []);

  const handoff = async (t = text) => {
    if (!t.trim() || busy) return;
    setBusy(true); setErr(null);
    try {
      const c = await api.post("/api/conversations", { json: { title: t.trim().slice(0, 40) } });
      await api.post("/api/conversations/{cid}/messages", { path: { cid: c.id }, json: { text: t, tz: tz() } });
      router.push(`/c/${c.id}`);
    } catch (e) { setErr(msgOf(e)); setBusy(false); }
  };
  const enableBrief = async () => {
    const [hh, mm] = hour.split(":").map(Number);
    try { await api.post("/api/brief", { json: { enabled: true, timezone: tz(), hour: hh, minute: mm } }); reload(); } catch (e) { setErr(msgOf(e)); }
  };
  const decide = async (a: S["PendingApproval"], d: "allow" | "deny") => {
    try { await api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid: a.run_id, call_id: a.id }, json: { decision: d } }); reloadAppr(); reload(); } catch (e) { setErr(msgOf(e)); }
  };

  const noModel = models && models.length === 0;
  return (
    <div className="page">
      <div className="row" style={{ gap: 16, alignItems: "center" }}>
        <AgentDots size={56} state={!h ? "idle" : h.paused ? "paused" : (appr?.length ?? 0) > 0 ? "waiting" : h.running.length ? "working" : "idle"} />
        <div><h1 className="greet">{now}</h1><p className="muted" style={{ margin: "2px 0 0" }}>{h?.paused ? "Paused — nothing runs in the background." : (appr?.length ?? 0) > 0 ? "Something needs you." : h?.running.length ? "Working on it." : "All quiet."}</p></div>
      </div>
      <Err msg={err} />
      {noModel && <div className="card attn"><b>Connect a model to get started.</b> <span className="muted">Add a provider (DeepSeek, OpenAI, Anthropic…) with your own key. </span><Link href="/settings">Open settings →</Link></div>}

      {appr && appr.length > 0 && (
        <section className="card attn">
          <h3>Needs you</h3>
          {appr.map((a) => (
            <div key={a.id} className="item">
              <div className="grow"><b>{a.name}</b> <span className="muted small">in {a.title}{a.unattended ? " · working in the background" : ""}</span><div className="clip small muted">{a.args}</div></div>
              <div className="row"><button className="btn primary sm" onClick={() => decide(a, "allow")}>Approve</button><button className="btn danger sm" onClick={() => decide(a, "deny")}>Decline</button></div>
            </div>
          ))}
        </section>
      )}

      {h && (h.brief.enabled
        ? h.brief.latest ? <section className="card briefcard"><h3>Morning brief <span className="muted small">· {ago(h.brief.latest.at)}</span></h3><Markdown text={h.brief.latest.text} /></section> : <section className="card"><h3>Morning brief is on</h3><p className="muted small">Your first brief arrives at the next scheduled time. <Link href="/scheduled">See schedule →</Link></p></section>
        : <section className="card"><h3>Start the day with a brief</h3>
            <p className="muted">Every morning your agent will message you the few things that matter: priorities, decisions waiting on you, what to prepare. It works better once you connect your calendar and email.</p>
            <div className="row wrap"><input type="time" aria-label="Brief time" value={hour} onChange={(e) => setHour(e.target.value)} style={{ width: 160 }} /><button className="btn primary" onClick={enableBrief}>Turn on morning brief</button><Link href="/connectors" className="small">Connect apps →</Link></div></section>)}

      {h && h.running.length > 0 && (
        <section className="card"><h3>Working now</h3>
          {h.running.map((r) => <div key={r.run_id} className="item"><span><i className="spin" style={{ marginRight: 8 }} />{r.title}{r.headless ? <span className="muted small"> · background</span> : ""}</span><Link href={r.conversation_id === h.main_id ? "/chat" : `/c/${r.conversation_id}`} className="small">Open →</Link></div>)}
        </section>
      )}

      <section className="card">
        <h3>Hand something off</h3>
        <div className="composer" style={{ boxShadow: "none" }}>
          <textarea rows={2} aria-label="What should the agent do?" value={text} placeholder="e.g. Research the best three options for … and give me a recommendation by tonight" onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !matchMedia("(max-width: 800px)").matches) { e.preventDefault(); handoff(); } }} />
          <div className="row between"><span className="muted small desktop-only">Starts a new channel. It keeps working even if you close this tab.</span><button className="send" aria-label="Send" disabled={!text.trim() || busy} onClick={() => handoff()}><Icon n="up" size={18} /></button></div>
        </div>
      </section>

      <div className="grid">
        <section className="card"><h3>Coming up</h3>
          {h?.upcoming?.length ? h.upcoming.map((t) => <div key={t.id} className="upnext"><time>{when(t.next_run_at)}</time><span className="clip">{t.title}</span></div>) : <p className="muted small">Nothing scheduled. Ask the agent for recurring work, or add it in <Link href="/scheduled">Scheduled</Link>.</p>}
        </section>
        <section className="card"><h3>Recent updates</h3>
          {h?.updates?.length ? h.updates.map((n) => <Link key={n.id} href={n.link ?? "/inbox"} style={{ display: "block", color: "inherit", padding: "4px 0" }}><b className={n.read ? "" : "serif"}>{n.title}</b> <span className="muted small">{ago(n.ts)}</span><div className="clip small muted">{n.body}</div></Link>) : <p className="muted small">When the agent finishes background work or needs your attention, it shows up here and in your Inbox.</p>}
        </section>
      </div>
    </div>
  );
}
