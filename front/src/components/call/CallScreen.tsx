"use client";
import { AnimatePresence, motion, useDragControls } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Decide from "@/components/Decide";
import Icon from "@/components/Icons";
import { canRemember, kindOf, target } from "@/components/steps";
import { useCall } from "@/lib/call/useCall";
import CallFace from "./CallFace";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
type PipWin = Window & { document: Document };
const SILENCE = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";

/**
 * A call that never blocks the app. Full screen to talk; minimise it to a floating pill and keep using everything
 * (other chats, Tasks…) while it listens and talks. Desktop Chrome can pop the pill out into an always-on-top window
 * (Document Picture-in-Picture) for other tabs and apps; phones get system media controls (Media Session).
 */
export default function CallScreen({ convId, title, from, minimized, onMinimize, onExpand, onClose }: {
  convId: string; title: string; from: { x: number; y: number }; minimized: boolean; onMinimize: () => void; onExpand: () => void; onClose: () => void;
}) {
  const [open, setOpen] = useState(true);
  const c = useCall(convId, () => setOpen(false));
  const [secs, setSecs] = useState(0), [pip, setPip] = useState<PipWin | null>(null);
  const scroller = useRef<HTMLDivElement>(null), stick = useRef(true), drag = useDragControls(), bounds = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setInterval(() => setSecs((s) => s + 1), 1000); return () => clearInterval(t); }, []);
  useEffect(() => { const el = scroller.current; if (el && stick.current) el.scrollTop = el.scrollHeight; }, [c.lines.length, c.ask]);
  // opening the call again always lands on the stage, wherever the history was left scrolled
  useEffect(() => { if (minimized) return; stick.current = true; const f = requestAnimationFrame(() => { const el = scroller.current; if (el) el.scrollTop = el.scrollHeight; }); return () => cancelAnimationFrame(f); }, [minimized]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape" && !minimized) onMinimize(); }; addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, [minimized, onMinimize]);

  // phones: system media controls (lock screen / notification shade) while the call runs
  useEffect(() => {
    // Only where it helps (phones / touch: lock screen and notification controls). Desktop has the pop-out window instead.
    // Skipped under automation: a playing media session stalls synthetic clicks in headless Chrome. NOT verified on a real phone.
    const ms = navigator.mediaSession; if (!ms || navigator.webdriver || !matchMedia("(pointer: coarse)").matches) return;
    const a = new Audio(SILENCE); a.loop = true; a.play().catch(() => {});
    try {
      ms.metadata = new MediaMetadata({ title: "Call with your agent", artist: title, artwork: [{ src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }] });
      const set = (n: string, f: () => void) => { try { ms.setActionHandler(n as MediaSessionAction, f); } catch { /* not supported */ } };
      set("hangup", c.hangUp); set("stop", c.hangUp); set("togglemicrophone", c.toggleMute); set("pause", c.toggleMute); set("play", c.toggleMute);
    } catch { /* */ }
    return () => { a.pause(); try { ms.metadata = null; ["hangup", "stop", "togglemicrophone", "pause", "play"].forEach((n) => { try { ms.setActionHandler(n as MediaSessionAction, null); } catch { /* */ } }); } catch { /* */ } };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { try { (navigator.mediaSession as MediaSession & { setMicrophoneActive?: (b: boolean) => void }).setMicrophoneActive?.(!c.muted); } catch { /* */ } }, [c.muted]);

  const popOut = async () => {
    const dpip = (window as unknown as { documentPictureInPicture?: { requestWindow: (o: object) => Promise<PipWin> } }).documentPictureInPicture; if (!dpip) return;
    const w = await dpip.requestWindow({ width: 360, height: 96 });
    // copy the CSS as text (a cloned <link> has a relative href that does not resolve in the new window), plus the font classes
    for (const sh of [...document.styleSheets]) {
      try { const st = w.document.createElement("style"); st.textContent = [...sh.cssRules].map((r) => r.cssText).join("\n"); w.document.head.appendChild(st); }
      catch { if (sh.href) { const l = w.document.createElement("link"); l.rel = "stylesheet"; l.href = sh.href; w.document.head.appendChild(l); } }
    }
    w.document.documentElement.className = document.documentElement.className; w.document.body.className = `${document.body.className} xpip-body`;
    w.document.documentElement.dataset.theme = "dark"; w.document.title = "Call";
    w.addEventListener("pagehide", () => setPip(null)); setPip(w);
  };
  useEffect(() => () => { pip?.close(); }, [pip]);
  const done = useRef(false);
  const finish = () => { if (!done.current) { done.current = true; onClose(); } };
  useEffect(() => { if (open) return; pip?.close(); const t = setTimeout(finish, 900); return () => clearTimeout(t); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  // phones: while minimised, the page gives the pill its own strip at the top (like a call bar) instead of letting it cover things
  useEffect(() => { const on = open && minimized && !pip; document.documentElement.toggleAttribute("data-call-min", on); return () => document.documentElement.removeAttribute("data-call-min"); }, [open, minimized, pip]);
  const canPip = typeof window !== "undefined" && "documentPictureInPicture" in window;

  const R = typeof window !== "undefined" ? Math.hypot(Math.max(from.x, innerWidth - from.x), Math.max(from.y, innerHeight - from.y)) : 2000;
  const you = c.phase === "hearing" || c.phase === "listening";
  const status = c.phase === "connecting" ? "Connecting" : c.phase === "error" ? "Something went wrong" : c.muted ? "Muted" : c.phase === "ending" ? "Goodbye" : "";
  // short states only: the pill must never grow with what is being said
  const pillLine = c.ask ? "Needs you" : c.muted ? "Muted" : ({ speaking: "Speaking", thinking: "Thinking", hearing: "Listening", listening: "Listening", connecting: "Connecting", ending: "Goodbye", approval: "Needs you", ended: "", error: "Problem" } as Record<string, string>)[c.phase] ?? "";
  const [decided, setDecided] = useState<string | null>(null);
  const tapDecide = async (d: "allow" | "deny") => { if (!c.ask || decided) return; setDecided(d); await new Promise((r) => setTimeout(r, 380)); await c.decide(d).catch(() => {}); setDecided(null); };

  const pill = (inPip: PipWin | null) => (
    <div className={"xpill" + (c.ask ? " ask" : "") + (inPip ? " inpip" : "")} data-phase={c.phase}>
      <button className="face" onClick={() => { if (inPip) { inPip.close(); window.focus(); } onExpand(); }} aria-label="Open the call">
        <CallFace levels={c.levels} size={46} className="xminiface" win={inPip ?? undefined} />
      </button>
      <button className="mid" onClick={() => { if (inPip) { inPip.close(); window.focus(); } onExpand(); }} aria-label="Open the call">
        <b className="clip">{title}</b><span className="clip">{mmss(secs)} · {pillLine}</span>
      </button>
      <AnimatePresence initial={false}>{c.ask && (
        <motion.span key={c.ask.id} className="asks" initial={{ opacity: 0, scale: 0.6, width: 0 }} animate={{ opacity: 1, scale: 1, width: "auto" }} exit={{ opacity: 0, scale: 0.6, width: 0 }} transition={{ type: "spring", stiffness: 420, damping: 30 }}>
          <button className={"r yes" + (decided === "allow" ? " done" : "")} onClick={() => tapDecide("allow")} aria-label={`Allow: ${kindOf(c.ask).verb} ${target(c.ask)}`} title={`Allow: ${kindOf(c.ask).verb} ${target(c.ask)}`}><Icon n="check" size={18} /></button>
          <button className={"r no" + (decided === "deny" ? " done" : "")} onClick={() => tapDecide("deny")} aria-label="Decline" title="Decline"><Icon n="x" size={18} /></button>
        </motion.span>)}</AnimatePresence>
      {!c.ask && <button className={"r" + (c.muted ? " on" : "")} onClick={c.toggleMute} aria-label={c.muted ? "Unmute" : "Mute"}><Icon n={c.muted ? "micoff" : "mic"} size={18} /></button>}
      <button className="r end" onClick={c.hangUp} aria-label="End call"><Icon n="hangup" size={18} /></button>
    </div>
  );

  return createPortal(<>
    <AnimatePresence onExitComplete={() => { if (!open) finish(); }}>
      {open && !minimized && (
        <motion.div key="full" className="xcall" role="dialog" aria-label={`Call with your agent: ${title}`} data-phase={c.phase}
          initial={{ clipPath: `circle(0px at ${from.x}px ${from.y}px)` }} animate={{ clipPath: `circle(${R}px at ${from.x}px ${from.y}px)` }}
          exit={{ clipPath: open ? `circle(28px at calc(100% - 60px) calc(100% - 60px))` : `circle(0px at ${from.x}px ${from.y}px)`, transition: { duration: 0.45, ease: [0.7, 0, 0.84, 0] } }} transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}>
          <div className="xcall-scroll" ref={scroller} onScroll={(e) => { const t = e.currentTarget; stick.current = t.scrollHeight - t.scrollTop - t.clientHeight < 60; }}>
            {c.lines.length > 0 && (
              <ol className="xcall-hist" aria-label="Earlier in this call">
                {c.lines.map((l) => <li key={l.id} className={l.who + (l.ok === false ? " no" : "")}>{l.who === "step" ? <><Icon n={l.icon ?? "tool"} size={14} /><span>{l.text}</span></> : <span>{l.text}</span>}</li>)}
              </ol>
            )}
            <section className="xcall-stage">
              <header className="xcall-top">
                <button className="xcall-min" onClick={onMinimize} aria-label="Minimise the call (keep talking)"><Icon n="down" size={20} /></button>
                <span className="dot" /><span className="clip">{title}</span><span className="t">{mmss(secs)}</span>
                {canPip ? <button className="xcall-min" onClick={async () => { await popOut(); onMinimize(); }} aria-label="Pop the call out over other windows"><Icon n="layers" size={18} /></button> : <span style={{ width: 40 }} />}
              </header>
              <div className="xcall-mid">
                <div className="xcall-fly" aria-live="polite">
                  <AnimatePresence>{c.flying.map((f) => (
                    <motion.div key={f.id} className="chip" initial={{ opacity: 0, y: 30, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -40, scale: 0.95, filter: "blur(6px)" }} transition={{ type: "spring", stiffness: 380, damping: 28 }}>
                      <Icon n={f.icon ?? "tool"} size={15} /><span className="clip">{f.text}</span>
                    </motion.div>))}</AnimatePresence>
                </div>
                <motion.div onClick={c.interrupt} title={c.phase === "speaking" ? "Tap to interrupt" : undefined} className={"xcall-face" + (you ? " you" : "")} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 18, delay: 0.15 }}>
                  <CallFace levels={c.levels} />
                </motion.div>
                <div className="xcall-cap" aria-live="polite">
                  <AnimatePresence mode="wait">
                    {status ? <motion.p key="st" className="st" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>{status}</motion.p>
                      : c.hint ? <motion.p key="h" className="hint" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>{c.hint}</motion.p>
                      : c.partial ? <motion.p key="you" className="you" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>{c.partial}</motion.p>
                      : c.caption ? <motion.p key={c.caption} className="agent" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.25 }}>{c.caption}</motion.p>
                      : null}
                  </AnimatePresence>
                </div>
              </div>
              <div className="xcall-bottom">
                <AnimatePresence>{c.ask && (
                  <motion.div key={c.ask.id} className="xcall-ask" initial={{ y: 80, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 60, opacity: 0 }} transition={{ type: "spring", stiffness: 360, damping: 30 }}>
                    <Decide icon={kindOf(c.ask).icon} verb={kindOf(c.ask).verb} target={c.ask.name === "bash" ? undefined : target(c.ask)} cmd={c.ask.name === "bash" ? String((c.ask.args as { command?: string }).command ?? "") : undefined}
                      sub="Say yes or no, or tap" session={canRemember(c.ask)} onDecide={(d) => c.decide(d)} />
                  </motion.div>)}</AnimatePresence>
                {c.error && <div className="banner" role="alert">{c.error}</div>}
                <div className="xcall-ctl">
                  <motion.button whileTap={{ scale: 0.9 }} className={"r" + (c.muted ? " on" : "")} onClick={c.toggleMute} aria-label={c.muted ? "Unmute" : "Mute"} aria-pressed={c.muted}><Icon n={c.muted ? "micoff" : "mic"} size={24} /></motion.button>
                  <motion.button whileTap={{ scale: 0.9 }} className="r end" onClick={c.hangUp} aria-label="End call"><Icon n="hangup" size={26} /></motion.button>
                </div>
              </div>
            </section>
          </div>
        </motion.div>
      )}
      {open && minimized && !pip && (
        <div key="pillwrap" ref={bounds} className="xpill-bounds">
          <motion.div className="xpill-drag" drag dragControls={drag} dragConstraints={bounds} dragElastic={0.12} dragMomentum={false}
            initial={{ opacity: 0, scale: 0.6, y: 30 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.7, y: 20 }} transition={{ type: "spring", stiffness: 420, damping: 30 }}>
            {pill(null)}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
    {open && pip && createPortal(pill(pip), pip.document.body)}
  </>, document.body);
}
