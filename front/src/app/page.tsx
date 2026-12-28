"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useCallHost } from "@/lib/call/CallHost";
import Icon from "@/components/Icons";
import Markdown from "@/components/Markdown";
import NeedsYou from "@/components/NeedsYou";
import AgentDots from "@/components/ui/AgentDots";
import WorkspaceMenu from "@/components/WorkspaceMenu";
import { Group, Row, Section } from "@/components/ui/List";
import Switch from "@/components/ui/Switch";
import { MicButton, VoiceStrip } from "@/components/voice/Mic";
import { ago, api, tz } from "@/lib/api";
import { useAppState } from "@/lib/app-state";
import { Err, msgOf, useGet } from "@/lib/ui";
import { useVoice } from "@/lib/voice/useVoice";

const greet = () => { const h = new Date().getHours(); return h < 5 ? "Still up?" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
const when = (iso: string) => { const d = new Date(iso), t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); return d.toDateString() === new Date().toDateString() ? t : d.toLocaleDateString([], { weekday: "short" }) + " " + t; };

export default function Home() {
  const router = useRouter();
  const { home: h, approvals: appr, reloadHome, reloadApprovals } = useAppState();
  const { data: models } = useGet("/api/models");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const host = useCallHost();
  const [err, setErr] = useState<string | null>(null);
  const [hello, setHello] = useState("");
  const ta = useRef<HTMLTextAreaElement>(null), textRef = useRef(text);
  textRef.current = text;
  const voice = useVoice(useCallback(() => textRef.current, []), setText);
  useEffect(() => { setHello(greet()); }, []);
  useEffect(() => { const el = ta.current; if (el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 220) + "px"; } }, [text]);

  const handoff = async () => {
    const t = text.trim();
    if (!t || busy) return;
    voice.release(); setBusy(true); setErr(null);
    try {
      const c = await api.post("/api/conversations", { json: { title: t.slice(0, 40) } });
      window.dispatchEvent(new Event("convs-changed"));
      await api.post("/api/conversations/{cid}/messages", { path: { cid: c.id }, json: { text: t, tz: tz() } });
      router.push(`/c/${c.id}`);
    } catch (e) { setErr(msgOf(e)); setBusy(false); }
  };
  const setBrief = async (on: boolean) => {
    try { await api.post("/api/brief", { json: { enabled: on, timezone: tz(), hour: 8, minute: 30 } }); reloadHome(); } catch (e) { setErr(msgOf(e)); }
  };

  const state = !h ? "idle" : h.paused ? "paused" : (appr?.length ?? 0) > 0 ? "waiting" : h.running.length ? "working" : "idle";
  return (
    <div className="xpage">
      <div className="xhero">
        <button className="mobile-only" style={{ background: "none", border: 0, padding: 0, cursor: "pointer" }} aria-label="Open channels" onClick={() => window.dispatchEvent(new Event("open-drawer"))}><AgentDots size={60} state={state} /></button>
        <span className="desktop-only"><AgentDots size={60} state={state} /></span>
        <div style={{ minWidth: 0 }}><h1>{hello}</h1>{h?.paused && <span className="xs">Paused. Nothing runs in the background.</span>}<WorkspaceMenu className="mobile-only" /></div>
        <div className="xtools">
          {h?.main_id && <button className="iconbtn" aria-label="Start a call" title="Call your agent" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); host.start(h.main_id, "Main thread", { x: r.x + r.width / 2, y: r.y + r.height / 2 }); }}><Icon n="call" /></button>}
          <Link href="/settings" className="iconbtn mobile-only" aria-label="Settings"><Icon n="gear" /></Link>
          <button className="iconbtn xbell mobile-only" aria-label="Notifications" onClick={() => window.dispatchEvent(new Event("open-bell"))}><Icon n="bell" />{(h?.unread ?? 0) > 0 && <em>{h?.unread}</em>}</button>
        </div>
      </div>
      <Err msg={err} />

      {(h?.keys_unreadable ?? 0) > 0 && <Group><Row icon="key" tone="amber" title="Your saved keys can't be read" sub="The app's secret changed. Enter the keys again" href="/settings/models" chev /></Group>}
      {models && models.length === 0 && <Group><Row icon="sparkle" tone="amber" title="Connect a model to begin" sub="Add DeepSeek, OpenAI, Anthropic…" href="/settings/models" chev /></Group>}
      <NeedsYou items={appr ?? []} onDone={() => { reloadApprovals(); reloadHome(); }} />

      <div className="xcomposer">
        <VoiceStrip v={voice} />
        <textarea ref={ta} rows={1} value={text} aria-label="What should the agent do?" enterKeyHint="send" placeholder="Hand something off…" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !matchMedia("(max-width: 800px)").matches) { e.preventDefault(); handoff(); } }} />
        <div className="xact"><MicButton v={voice} /><button className="send" aria-label="Send" disabled={!text.trim() || busy} onClick={handoff}><Icon n={busy ? "spin" : "up"} spin={busy} size={18} /></button></div>
      </div>
      {voice.sheet}

      {h && h.running.length > 0 && (
        <Section title="Working now"><Group>{h.running.map((r) => <Row key={r.run_id} dot="run" title={r.title} sub={r.headless ? "On its own" : undefined} href={r.conversation_id === h.main_id ? "/chat" : `/c/${r.conversation_id}`} chev />)}</Group></Section>
      )}

      {h && (h.brief.enabled && h.brief.latest
        ? <section className="xcardbox xbrief"><h3><Icon n="sunrise" size={18} />Morning brief <span className="xs">{ago(h.brief.latest.at)}</span></h3><Markdown text={h.brief.latest.text} /></section>
        : <Group><Row icon="sunrise" title="Morning brief" sub={h.brief.enabled ? "Your first one arrives tomorrow morning" : "A few lines to start the day"} right={<Switch checked={h.brief.enabled} onChange={setBrief} label="Morning brief" />} /></Group>)}

      {h && h.upcoming.length > 0 && (
        <Section title="Coming up" right={<Link href="/tasks" className="xs">All tasks</Link>}>
          <div className="xcardbox"><ul className="xtimeline">{h.upcoming.map((t) => <li key={t.id}><i className="xdot" /><span className="xmain"><time>{when(t.next_run_at)}</time><span className="xt">{t.title}</span></span></li>)}</ul></div>
        </Section>
      )}
    </div>
  );
}
