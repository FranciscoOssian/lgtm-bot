"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, tz } from "@/lib/api";
import { consumeRunStream } from "@/lib/api/stream";
import type { RunEvent, ToolCall } from "@/lib/types";
import { kindOf, target } from "@/components/steps";
import { getVoice, deviceLang, speechCtor, type VoiceCfg } from "@/lib/voice/config";
import { startVoice, type Session } from "@/lib/voice/engines";
import { createSpeaker, getSpeak, sentenceSplitter, type Speaker } from "@/lib/voice/speak";
import { yesNo } from "./yesno";

export type Phase = "connecting" | "listening" | "hearing" | "thinking" | "speaking" | "approval" | "ending" | "ended" | "error";
export type Line = { id: string; who: "you" | "agent" | "step"; text: string; icon?: string; ok?: boolean };
type D = "allow" | "deny" | "allow_session";

const TURN_GAP_MS = 900;      // this much quiet after you stop = your turn is over
const words = (s: string) => s.trim().split(/\s+/).filter(Boolean);
const ECHO_TAIL_MS = 2500;    // recognisers deliver words up to ~1-2 s late: what the agent said stays "suspect" this long after it said it
const norm = (w: string) => w.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]/g, "");

/** Remembers what the agent said recently, to tell its own voice (through the speakers) from yours. */
function echoGuard() {
  let recent: { words: Set<string>; until: number }[] = [];
  return {
    spoke(text: string) { recent.push({ words: new Set(words(text).map(norm).filter(Boolean)), until: Infinity }); recent = recent.slice(-4); },
    stopped() { const t = Date.now() + ECHO_TAIL_MS; recent.forEach((r) => { if (r.until === Infinity) r.until = t; }); },
    /** share of the heard words that the agent itself just said (0..1) */
    overlap(text: string) {
      const now = Date.now(), live = recent.filter((r) => r.until > now); if (!live.length) return 0;
      const ws = words(text).map(norm).filter(Boolean); if (!ws.length) return 0;
      return ws.filter((w) => live.some((r) => r.words.has(w))).length / ws.length;
    },
    active() { const now = Date.now(); return recent.some((r) => r.until > now); },
  };
}

/**
 * A voice call on an existing conversation: the same agent, tools, rules and memory as the chat.
 * Listens all the time; your turn ends after a short pause; the reply is spoken sentence by sentence while the model still writes;
 * talking over it stops it (barge-in). Approvals: tap, or say yes/no. A declined action never ends the call.
 * The agent may hang up only through end_call (after you said yes); silence never ends anything.
 */
export function useCall(convId: string, onClose: () => void) {
  const [phase, setPhase] = useState<Phase>("connecting");
  const [partial, setPartial] = useState(""), [caption, setCaption] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]), [flying, setFlying] = useState<Line[]>([]);
  const [ask, setAsk] = useState<ToolCall | null>(null), [muted, setMuted] = useState(false), [error, setError] = useState<string | null>(null), [hint, setHint] = useState<string | null>(null);
  const R = useRef({ phase: "connecting" as Phase, mic: 0, buf: "", timer: 0 as unknown as ReturnType<typeof setTimeout>, run: null as string | null, abort: null as AbortController | null,
    stt: null as Session | null, spk: null as Speaker | null, echo: echoGuard(), echoDropped: 0, ending: false, ask: null as ToolCall | null, askRun: null as string | null,
    decided: new Set<string>(), said: "", sentence: "", lang: "en-US", closed: false, muted: false, split: null as ReturnType<typeof sentenceSplitter> | null });
  const set = (p: Phase) => { R.current.phase = p; setPhase(p); };
  const add = (l: Omit<Line, "id">) => setLines((x) => [...x, { ...l, id: Math.random().toString(36).slice(2) }]);
  const fly = (l: Omit<Line, "id">) => { const it = { ...l, id: Math.random().toString(36).slice(2) }; setFlying((x) => [...x.slice(-2), it]); setTimeout(() => setFlying((x) => x.filter((y) => y.id !== it.id)), 2600); };

  const finishTurnIfIdle = () => {
    const r = R.current;
    if (r.run || !r.spk?.idle()) return;
    if (r.ending) { set("ending"); setTimeout(() => { if (!r.closed) close(); }, 1600); return; }
    if (r.phase !== "approval") set("listening");
  };

  const stream = async (runId: string) => {
    const r = R.current; r.run = runId; r.said = "";
    const ac = new AbortController(); r.abort = ac;
    r.split = sentenceSplitter((s) => { r.spk?.say(s); });
    try {
      await consumeRunStream(runId, (ev) => {
        if (ev.type === "assistant_start") { if (r.said.trim()) { add({ who: "agent", text: r.said.trim() }); } r.said = ""; r.muted = false; r.split = sentenceSplitter((s) => { r.spk?.say(s); }); }
        else if (ev.type === "text_delta") { r.said += ev.delta; if (!r.muted) r.split?.push(ev.delta); }
        else if (ev.type === "tool_call") { if (r.said.trim()) { add({ who: "agent", text: r.said.trim() }); r.said = ""; } const k = kindOf(ev as ToolCall); const t = `${k.verb} ${target(ev as ToolCall)}`.trim(); fly({ who: "step", text: t, icon: k.icon }); add({ who: "step", text: t, icon: k.icon }); }
        else if (ev.type === "approval_request") {
          const c = { id: ev.id, name: ev.name, args: ev.args, access: ev.access } as ToolCall; r.ask = c; r.askRun = runId; setAsk(c); set("approval");
        } else if (ev.type === "tool_result") { if (r.ask?.id === ev.id) { r.ask = null; r.askRun = null; setAsk(null); } }
        else if (ev.type === "call_end") r.ending = true;
        else if (ev.type === "error") setError(ev.message);
      }, { signal: ac.signal });
    } catch (e) { if ((e as Error).name !== "AbortError") setError(String((e as Error).message ?? e)); }
    if (!r.muted) r.split?.flush();
    if (r.said.trim()) add({ who: "agent", text: r.said.trim() });
    r.run = null; r.abort = null;
    if (r.phase === "thinking" && r.spk?.idle()) finishTurnIfIdle();
    else if (r.phase !== "speaking") finishTurnIfIdle();
  };

  const bargeIn = () => {
    const r = R.current;
    r.spk?.stop();
    r.muted = !!r.run;
    set("hearing");
  };

  const decide = useCallback(async (d: D) => {
    const r = R.current, c = r.ask, rid = r.askRun || r.run; if (!c || !rid) return;
    await api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid, call_id: c.id }, json: { decision: d } });
    r.decided.add(c.id);
    add({ who: "step", text: `${d === "deny" ? "Declined" : "Allowed"}: ${kindOf(c).verb} ${target(c)}`.trim(), icon: d === "deny" ? "x" : "check", ok: d !== "deny" });
    r.ask = null; r.askRun = null; setAsk(null); set(r.run ? "thinking" : "listening");      // the run continues either way; a "no" never ends the call
  }, []);

  const submit = async (text: string) => {
    const r = R.current; text = text.trim(); if (!text) return;
    setPartial("");
    if (r.ask) {                                       // an approval is open: this turn answers it
      const a = yesNo(text);
      if (a === "unclear") { setHint(r.lang.startsWith("pt") ? "Diga sim ou não, ou toque" : "Say yes or no, or tap"); setTimeout(() => setHint(null), 3000); return; }
      add({ who: "you", text }); await decide(a); return;
    }
    if (r.run || !r.spk?.idle()) bargeIn();
    add({ who: "you", text }); set("thinking");
    try {
      const { run_id } = await api.post("/api/conversations/{cid}/messages", { path: { cid: convId }, json: { text, tz: tz(), mode: "call" } });
      if (run_id === r.run) return;
      stream(run_id);
    } catch (e) { setError(String((e as Error).message ?? e)); set("listening"); }
  };
  const submitRef = useRef(submit); submitRef.current = submit;
  const streamRef = useRef(stream); streamRef.current = stream;

  useEffect(() => {
    if (!convId) return;
    const tick = () => {
      const r = R.current;
      if (r.closed || document.hidden) return;
      api.get("/api/approvals").then((list) => {
        const cur = R.current;
        if (cur.closed) return;
        const mine = list.filter((a) => a.conversation_id === convId && a.run_id !== cur.run && !cur.decided.has(a.id));
        if (cur.ask) {
          if (cur.askRun !== cur.run && !mine.some((a) => a.id === cur.ask?.id)) {
            cur.ask = null; cur.askRun = null; setAsk(null);
            if (cur.phase === "approval") set(cur.run ? "thinking" : "listening");
          }
        } else if (mine.length) {
          const a = mine[0];
          let args: Record<string, unknown> = {};
          try { args = JSON.parse(a.args); } catch { args = a.name === "bash" ? { command: a.args } : {}; }
          const c = { id: a.id, name: a.name, args, access: a.name === "bash" ? "exec" : undefined } as ToolCall;
          cur.ask = c; cur.askRun = a.run_id; setAsk(c); set("approval");
        }
      }).catch(() => {});
      if (r.run) return;
      api.get("/api/conversations/{cid}", { path: { cid: convId } }).then((c) => {
        if (c.active_run_id && !R.current.run && !R.current.closed) streamRef.current(c.active_run_id);
      }).catch(() => {});
    };
    tick();
    const t = setInterval(tick, 3000);
    return () => clearInterval(t);
  }, [convId]);

  const listen = useCallback(async (cfg: VoiceCfg) => {
    const r = R.current;
    const fake = navigator.webdriver && localStorage.getItem("call.fakestt");   // automation: a microphone stand-in that goes through the SAME handlers
    const engine: typeof startVoice = fake ? async (_c, h) => { (window as unknown as { __stt: unknown }).__stt = h; return { stop: () => {} }; } : startVoice;
    r.stt = await engine(cfg, {
      level: (n) => { r.mic = n; },
      partial: (t) => {
        if (!t) { setPartial(""); return; }   // an empty partial is "nothing in progress", NOT new speech: it must not cancel the end-of-turn timer
        const ov = r.echo.overlap(t);
        if (ov >= 0.5) return;                 // the agent hearing itself: ignore completely
        setPartial(t);
        clearTimeout(r.timer);                 // real words in progress: your turn is not over yet
        // talking over the agent stops it: needs a few words that are clearly NOT its own voice
        if ((r.phase === "speaking" || r.phase === "thinking") && words(t).length >= 3 && ov < 0.34) bargeIn();
        else if (r.phase === "listening") set("hearing");
      },
      final: (t) => {
        if (!t.trim()) return;
        const ov = r.echo.overlap(t), busy = r.phase === "speaking" || !r.spk?.idle();
        if (ov >= 0.5 || (busy && ov > 0.2)) { r.echoDropped += 1; setPartial(""); return; }   // its own voice, late: never a turn
        r.buf = `${r.buf} ${t}`.trim(); clearTimeout(r.timer); r.timer = setTimeout(() => { const s = r.buf; r.buf = ""; submitRef.current(s); }, TURN_GAP_MS);
      },
      status: () => {},
      error: (m) => setError(m),
      end: () => {},
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const close = useCallback(() => {
    const r = R.current; if (r.closed) return; r.closed = true;
    try { r.stt?.stop(); } catch { /* */ } r.spk?.close();
    if (r.run) { api.post("/api/runs/{rid}/cancel", { path: { rid: r.run } }).catch(() => {}); r.abort?.abort(); }
    set("ended"); onClose();
  }, [onClose]);

  useEffect(() => {
    const r = R.current;
    const v: VoiceCfg = getVoice() ?? { engine: speechCtor() ? "browser" : "whisper", lang: deviceLang() };
    r.lang = v.lang;
    const sp = getSpeak() ?? { engine: "browser" as const };
    const spk = createSpeaker(sp, v.lang); r.spk = spk;
    spk.onSentence((s) => { r.sentence = s ?? ""; if (s) r.echo.spoke(s); else r.echo.stopped(); setCaption(s); if (s && r.phase !== "approval" && r.phase !== "ending") set("speaking"); });
    spk.onIdle(() => { r.echo.stopped(); if (r.phase === "speaking") { if (r.run) set("thinking"); else finishTurnIfIdle(); } else if (!r.run) finishTurnIfIdle(); });
    listen(v).then(() => set("listening")).catch((e) => { setError(String((e as Error).message ?? e)); set("error"); });
    // test hook (automation only): feed a recognised utterance without a microphone
    if (navigator.webdriver) (window as unknown as { __call: unknown }).__call = { phase: () => R.current.phase, echoDropped: () => R.current.echoDropped };
    return () => { r.closed = true; try { r.stt?.stop(); } catch { /* */ } spk.close(); r.abort?.abort(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleMute = async () => {
    const r = R.current;
    if (!muted) { try { r.stt?.stop(); } catch { /* */ } r.stt = null; r.mic = 0; setMuted(true); }
    else { setMuted(false); await listen(getVoice() ?? { engine: speechCtor() ? "browser" : "whisper", lang: r.lang }).catch((e) => setError(String(e))); }
  };

  /** tap the face: stop talking now and listen */
  const interrupt = () => { const r = R.current; if (r.phase === "speaking" || r.phase === "thinking") { bargeIn(); set("listening"); } };
  return { phase, partial, caption, lines, flying, ask, muted, error, hint, decide, toggleMute, hangUp: close, interrupt,
    levels: { mic: () => R.current.mic, voice: () => R.current.spk?.level() ?? 0, phase: () => R.current.phase } };
}
