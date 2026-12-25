"use client";
import { takeResume } from "@/lib/oauth/signin";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, tz, type S } from "@/lib/api";
import { consumeRunStream } from "@/lib/api/stream";
import { msgOf } from "@/lib/ui";
import { useVoice } from "@/lib/voice/useVoice";
import { MicButton, VoiceStrip } from "@/components/voice/Mic";
import { toMsg, type Conv, type ModelCfg, type Msg, type Question, type RunEvent, type Todo } from "@/lib/types";
import { motion } from "motion/react";
import Icon from "./Icons";
import AgentDots from "./ui/AgentDots";
import ProgressRing from "./ui/ProgressRing";
import Tip from "./ui/Tip";
import Markdown from "./Markdown";
import NeedsYou from "./NeedsYou";
import { agentsChanged } from "@/lib/agents";
import SidePanel from "./SidePanel";
import Turn from "./Turn";
import { useCallHost } from "@/lib/call/CallHost";

/** Only the newest turns are mounted; older ones come in as you scroll up. */
const PAGE = 30;
const SUGGEST_MAIN = ["What should I focus on today?", "Remind me tomorrow morning to follow up on this", "Keep an eye on this and tell me if something changes", "Draft a reply for me to review"];
type Decision = "allow" | "allow_session" | "deny";
const isAnswer = (m: Msg) => m.tool_calls.length === 0 && m.text.trim() !== "";

/** id=null → a new channel is created on first send. main=true → the single continuous thread. */
/** draft=true: the throw-away chat inside Tasks (no header, no suggestions). autoSend: first message to send once loaded. */
export default function Chat({ id, main = false, draft = false, autoSend }: { id: string | null; main?: boolean; draft?: boolean; autoSend?: string }) {
  const autoSent = useRef(false);
  const router = useRouter();
  const [conv, setConv] = useState<Conv | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [models, setModels] = useState<ModelCfg[]>([]);
  const [modelId, setModelId] = useState<string>("");
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<{ name: string; content: string }[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [todos, setTodos] = useState<Todo[]>([]);
  const [question, setQuestion] = useState<Question | null>(null);
  const [approvals, setApprovals] = useState<S["PendingApproval"][]>([]);
  const [panel, setPanel] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [tick, setTick] = useState(0);
  const host = useCallHost();
  const runRef = useRef<string | null>(null);
  const currentRef = useRef<string | undefined>(undefined);
  const abortRef = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const [shown, setShown] = useState(PAGE);
  const hidden = useRef(0);
  const beforeEarlier = useRef(0); // scroll height before older turns are added, to keep the same text on screen
  const inputRef = useRef(input);
  inputRef.current = input;
  const voice = useVoice(useCallback(() => inputRef.current, []), setInput);
  const box = useRef<HTMLTextAreaElement>(null);
  // the box follows its content both ways: grows while typing, shrinks back when sent or cleared
  useLayoutEffect(() => { const t = box.current; if (!t) return; t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }, [input]);

  useEffect(() => { api.get("/api/models").then((m) => setModels(m.filter((x) => x.enabled))).catch(() => {}); }, []);
  useEffect(() => { const q = matchMedia("(max-width: 800px)"); setMobile(q.matches); const f = () => setMobile(q.matches); q.addEventListener("change", f); return () => q.removeEventListener("change", f); }, []);

  const handle = useCallback((ev: RunEvent) => {
    switch (ev.type) {
      case "assistant_start":
        currentRef.current = ev.message_id;
        setMsgs((m) => {
          const fresh: Msg = { id: ev.message_id, role: "assistant", text: "", reasoning: "", tool_calls: [], attachments: [], model: ev.model };
          return m.some((x) => x.id === ev.message_id) ? m.map((x) => (x.id === ev.message_id ? fresh : x)) : [...m, fresh];
        }); break;
      case "text_delta": case "reasoning_delta":
        setMsgs((m) => { const i = m.findIndex((x) => x.id === currentRef.current); if (i < 0) return m; const l = m[i];
          const c = [...m]; c[i] = ev.type === "text_delta" ? { ...l, text: l.text + ev.delta } : { ...l, reasoning: l.reasoning + ev.delta }; return c; }); break;
      case "tool_call":
        setMsgs((m) => { const i = m.findIndex((x) => x.id === currentRef.current); if (i < 0) return m; const l = m[i]; const c = [...m];
          c[i] = { ...l, tool_calls: [...l.tool_calls.filter((t) => t.id !== ev.id), { id: ev.id, name: ev.name, args: ev.args }] }; return c; }); break;
      case "approval_request":
        setMsgs((m) => m.map((x) => ({ ...x, tool_calls: x.tool_calls.map((t) => (t.id === ev.id ? { ...t, awaiting: true, access: ev.access, reason: ev.reason ?? undefined } : t)) }))); break;
      case "tool_result":
        agentsChanged(); // a new, messaged or stopped agent shows up without waiting for the next poll
        setMsgs((m) => m.map((x) => ({ ...x, tool_calls: x.tool_calls.map((t) => (t.id === ev.id ? { ...t, awaiting: false, result: ev.result, is_error: ev.is_error, duration_ms: ev.duration_ms } : t)) })));
        setQuestion((q) => (q && q.id === ev.id ? null : q)); break;
      case "question_request": setQuestion({ id: ev.id, question: ev.question, options: ev.options }); break;
      case "usage": setMsgs((m) => m.map((x) => (x.id === ev.message_id ? { ...x, usage: { input: ev.input, output: ev.output, cached: ev.cached, cost: ev.cost, duration_ms: ev.duration_ms } } : x))); break;
      case "todo_update": setTodos(ev.todos); break;
      case "compact":
        // the run folded its old context into a handoff summary: show it as a work step, not as an answer.
        // A step with no args and an ok result renders as a content-free line (Turn.tsx), so the raw SSE
        // sequence number never shows up in the chat.
        if (ev.status === "done") setMsgs((m) => { const i = m.findIndex((x) => x.id === currentRef.current); if (i < 0) return m; const l = m[i]; const c = [...m];
          c[i] = { ...l, tool_calls: [...l.tool_calls, { id: `compact-${ev.i ?? Date.now()}`, name: "compact_context", args: {}, result: "ok" }] }; return c; });
        break;
      case "workspace_changed": setTick((t) => t + 1); break;
      case "error": setError(ev.message); break;
      default: break; // run_start, memory_retrieval, done: nothing to render
    }
  }, []);

  const attach = useCallback(async (runId: string, cid: string | null) => {
    runRef.current = runId; setRunning(true);
    const ac = new AbortController(); abortRef.current = ac;
    try {
      await consumeRunStream(runId, handle, { signal: ac.signal });
    } catch (e) { if ((e as Error).name !== "AbortError") setError(msgOf(e)); }
    setRunning(false); setQuestion(null); runRef.current = null; setTick((t) => t + 1);
    window.dispatchEvent(new Event("convs-changed"));
    if (cid) api.get("/api/conversations/{cid}", { path: { cid } }).then((c) => { setMsgs(c.messages.map(toMsg)); setTodos(c.todos ?? []); }).catch(() => {});
  }, [handle]);

  useEffect(() => {
    if (!id) return;
    api.get("/api/conversations/{cid}", { path: { cid: id } }).then((c) => {
      setConv(c); setMsgs(c.messages.map(toMsg)); setModelId(c.model_config_id ?? ""); setTodos(c.todos ?? []);
      if (c.active_run_id) attach(c.active_run_id, id);
      else if (autoSend && !autoSent.current && c.messages.length === 0) { autoSent.current = true; sendRef.current?.(autoSend); }
      else { const r = takeResume(window.location.pathname); if (r) sendRef.current?.(r); }   // back from a sign-in started on a connect card
    }).catch((e) => setError(msgOf(e)));
    return () => abortRef.current?.abort();
  }, [id, attach]);

  useEffect(() => {
    const h = (e: Event) => { if (id && (e as CustomEvent).detail === id) api.get("/api/conversations/{cid}", { path: { cid: id } }).then((c) => setMsgs(c.messages.map(toMsg))).catch(() => {}); };
    window.addEventListener("call-ended", h); return () => window.removeEventListener("call-ended", h);
  }, [id]);

  // The agent can post here on its own (scheduled work, follow-ups): pick those messages up while the page is open.
  useEffect(() => {
    if (!id) return;
    const look = () => {
      if (runRef.current || document.hidden) return;
      api.get("/api/conversations/{cid}", { path: { cid: id } }).then((c) => { setMsgs((cur) => (c.messages.length !== cur.length ? c.messages.map(toMsg) : cur)); if (c.active_run_id && !runRef.current) attach(c.active_run_id, id); }).catch(() => {});
    };
    const t = setInterval(look, 12000);
    // one of this chat's agents just finished: its report is about to be answered, so look right away
    let soon: ReturnType<typeof setTimeout>[] = [];
    const done = (e: Event) => { if ((e as CustomEvent).detail === id) soon = [300, 2000].map((ms) => setTimeout(look, ms)); };
    window.addEventListener("agent-finished", done);
    return () => { clearInterval(t); soon.forEach(clearTimeout); window.removeEventListener("agent-finished", done); };
  }, [id, attach]);

  const reloadApprovals = useCallback(() => {
    if (!id || document.hidden) return;
    api.get("/api/approvals").then(setApprovals).catch(() => {});
  }, [id]);

  // Approvals from a subagent belong to this (root) conversation but are not on its run stream: poll them.
  useEffect(() => {
    if (!id) return;
    reloadApprovals();
    const t = setInterval(reloadApprovals, 3000);
    return () => clearInterval(t);
  }, [id, reloadApprovals]);

  const inlineApprovalIds = new Set(msgs.flatMap((m) => m.tool_calls.filter((t) => t.awaiting).map((t) => t.id)));
  const pendingApprovals = approvals.filter((a) => a.conversation_id === id && a.run_id !== runRef.current && !inlineApprovalIds.has(a.id));
  useEffect(() => { const el = scroller.current; if (el && stick.current) el.scrollTop = el.scrollHeight; }, [msgs, running, question]);

  const send = async (text = input) => {
    if (!text.trim() && !files.length) return;
    setError(null);
    if (voice.active) voice.release();
    let cid = id;
    try {
      if (!cid) { const c = await api.post("/api/conversations", { json: { model_config_id: modelId || null } }); cid = c.id; }
      const atts = files; setInput(""); setFiles([]);
      setMsgs((m) => [...m, { id: "tmp" + Date.now(), role: "user", text, reasoning: "", tool_calls: [], attachments: atts.map((a) => ({ name: a.name })) }]);
      stick.current = true;
      const { run_id } = await api.post("/api/conversations/{cid}/messages", { path: { cid }, json: { text, attachments: atts, tz: tz() } });
      if (run_id === runRef.current) return;
      if (!id) { window.dispatchEvent(new Event("convs-changed")); router.replace(`/c/${cid}`); return; } // the new page mounts and re-attaches to the live run
      attach(run_id, cid);
    } catch (e) { setError(msgOf(e)); }
  };

  const sendRef = useRef(send); sendRef.current = send;
  const stop = () => { if (runRef.current) api.post("/api/runs/{rid}/cancel", { path: { rid: runRef.current } }).catch(() => {}); };
  const approve = (callId: string, d: Decision) => {
    if (!runRef.current) return;
    setMsgs((m) => m.map((x) => ({ ...x, tool_calls: x.tool_calls.map((t) => (t.id === callId ? { ...t, awaiting: false } : t)) })));
    api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid: runRef.current, call_id: callId }, json: { decision: d } }).catch((e) => setError(msgOf(e)));
  };
  const answer = (a: string) => {
    if (!question || !runRef.current) return;
    api.post("/api/runs/{rid}/answers/{call_id}", { path: { rid: runRef.current, call_id: question.id }, json: { answer: a } }).catch((e) => setError(msgOf(e)));
    setQuestion(null);
  };
  const regenerate = async () => {
    if (!id || running) return;
    try {
      const { run_id } = await api.post("/api/conversations/{cid}/regenerate", { path: { cid: id }, query: { tz: tz() } });
      setMsgs((m) => { let i = m.length - 1; while (i >= 0 && m[i].role !== "user") i--; return m.slice(0, i + 1); }); attach(run_id, id);
    } catch (e) { setError(msgOf(e)); }
  };
  const patchConv = (p: { title?: string; model_config_id?: string | null }) => { if (id) api.patch("/api/conversations/{cid}", { path: { cid: id }, json: p }).catch(() => {}); };
  const rename = () => { const t = prompt("Channel name", conv?.title ?? ""); if (t && conv) { setConv({ ...conv, title: t }); patchConv({ title: t }); window.dispatchEvent(new Event("convs-changed")); } };

  const pickFiles = async (list: FileList | null) => {
    if (!list) return;
    const out = [...files];
    for (const f of Array.from(list).slice(0, 5)) {
      if (f.size > 100_000) { setError(`${f.name}: text files up to 100 KB`); continue; }
      out.push({ name: f.name, content: await f.text() });
    }
    setFiles(out.slice(0, 5));
  };

  // The thread is rebuilt only when the messages change, never on a keystroke: typing stays fast in a long chat.
  const actions = useRef({ approve, send, regenerate });
  actions.current = { approve, send, regenerate };
  const thread = useMemo(() => {
    // user message, then one Turn per run of assistant rounds
    const groups: ({ user: Msg; rounds?: undefined } | { user?: undefined; rounds: Msg[] })[] = [];
    for (const m of msgs) {
      const g = groups[groups.length - 1];
      if (m.role === "user") groups.push({ user: m });
      // a reply that closed a run stays a reply: an answer the agent started on its own (a report came in) gets its own turn
      else if (g && g.rounds && m.model !== "background" && g.rounds[0].model !== "background" && !isAnswer(g.rounds[g.rounds.length - 1])) g.rounds.push(m);
      else groups.push({ rounds: [m] });
    }
    // while you read older turns the window does not slide, so nothing above you disappears
    const start = Math.max(0, groups.length - shown);
    hidden.current = stick.current ? start : Math.min(hidden.current, start);
    return groups.slice(hidden.current).map((g, i) => {
      const gi = hidden.current + i;
      return g.user ? (
        <motion.div key={g.user.id} className="umsg" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.22 }}><div className="bubble">
          {g.user.attachments?.map((a) => <span key={a.name} className="attach"><Icon n="clip" size={14} />{a.name}</span>)}
          <div className="pre">{g.user.text}</div>
        </div></motion.div>
      ) : (
        <Turn key={g.rounds[0].id} rounds={g.rounds} live={running && gi === groups.length - 1} last={gi === groups.length - 1}
          onApprove={(c, d) => actions.current.approve(c, d)} onSend={(t) => actions.current.send(t)}
          onRetry={id && !running ? () => actions.current.regenerate() : undefined}
          onContinue={!running ? () => actions.current.send("Continue from where you stopped, then give me the final answer.") : undefined} />
      );
    });
  }, [msgs, running, shown, id]);
  const earlier = () => {
    if (!scroller.current || beforeEarlier.current) return;
    beforeEarlier.current = scroller.current.scrollHeight;
    stick.current = false;
    setShown((n) => n + PAGE);
  };
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && beforeEarlier.current) { el.scrollTop += el.scrollHeight - beforeEarlier.current; beforeEarlier.current = 0; }
  }, [shown]);
  const awaiting = !!question || msgs.some((m) => m.tool_calls.some((t) => t.awaiting));
  const dotState = awaiting ? "waiting" : running ? "working" : "idle";
  const last = msgs.length ? msgs[msgs.length - 1] : null;
  const showThinking = running && last?.role === "user";
  const empty = msgs.length === 0 && !running;
  const title = main ? "Main thread" : conv?.title ?? "New channel";

  return (
    <div className={"chat" + (draft ? " draft" : "")}>
      <div className="chatcol">
        {!draft && <header className="chathead">
          <div className="row" style={{ minWidth: 0 }}>
            <button className="iconbtn mobile-only" data-drawer-opener aria-label="Open menu" onClick={() => window.dispatchEvent(new Event("open-drawer"))}><Icon n="side" /></button>
            <AgentDots size={26} state={dotState} />
            <div className="clip title" onDoubleClick={() => !main && rename()} title={main ? "" : "Double-click to rename"}>{main ? "" : "# "}{title}</div>
          </div>
          <div className="row">
            <select className="sel" aria-label="Model" value={modelId} onChange={(e) => { setModelId(e.target.value); patchConv({ model_config_id: e.target.value || null }); }}>
              <option value="">Auto model</option>
              {models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
            {id && <Tip label="Call your agent"><button className="iconbtn" aria-label="Start a call" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); host.start(id, main ? "Main thread" : conv?.title ?? "Chat", { x: r.x + r.width / 2, y: r.y + r.height / 2 }); }}><Icon n="call" size={18} /></button></Tip>}
            <Tip label={panel ? "Hide plan and files" : "Plan and files"}>
              <button className="iconbtn ringbtn" aria-label="Progress and files" aria-pressed={panel} onClick={() => setPanel(!panel)}>
                <ProgressRing done={todos.filter((t) => t.status === "completed").length} total={todos.length} running={running && todos.length > 0} size={34}><Icon n="list" size={15} /></ProgressRing>
              </button>
            </Tip>
          </div>
        </header>}

        <div className="scroll" ref={scroller} onScroll={(e) => { const t = e.currentTarget; stick.current = t.scrollHeight - t.scrollTop - t.clientHeight < 80; if (t.scrollTop < 300 && hidden.current > 0) earlier(); }}>
          <div className="thread">
            {empty && !draft && (
              <div className="hero">
                <AgentDots size={72} state={dotState} shape="flower" />
                <h1>{main ? "How can I help?" : "A new channel"}</h1>
                <p className="muted">{main ? "I remember you, work in the background, and tell you when something needs you." : "One topic, one thread. I keep the context of this channel separate."}
                  {models.length === 0 && <> <a href="/settings">Connect a model first →</a></>}</p>
                {main && <div className="chips">{SUGGEST_MAIN.map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}</div>}
              </div>
            )}
            {hidden.current > 0 && <button className="chip" style={{ alignSelf: "center" }} onClick={earlier}>Show earlier messages</button>}
            {thread}
            {showThinking && <Turn rounds={[]} live last onApprove={approve} />}
            {question && (
              <div className="qcard">
                <p>{question.question}</p>
                <div className="row wrap">
                  {question.options.map((o) => <button key={o} className="btn" onClick={() => answer(o)}>{o}</button>)}
                  <input style={{ flex: 1, minWidth: 160 }} aria-label="Your answer" placeholder="Or type an answer and press Enter" onKeyDown={(e) => { if (e.key === "Enter" && e.currentTarget.value.trim()) answer(e.currentTarget.value.trim()); }} />
                </div>
              </div>
            )}
            {error && <div className="banner" role="alert">{error}<button onClick={() => setError(null)} aria-label="Dismiss"><Icon n="x" size={14} /></button></div>}
          </div>
        </div>

        <div className="composerwrap"><div className="thread">
          {pendingApprovals.length > 0 && <NeedsYou items={pendingApprovals} onDone={reloadApprovals} />}
          <div className="composer" data-agent-source>
            {files.length > 0 && <div className="row wrap">{files.map((f, i) => <span key={i} className="attach"><Icon n="clip" size={14} />{f.name}<button aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><Icon n="x" size={12} /></button></span>)}</div>}
            <VoiceStrip v={voice} />
            <textarea ref={box} rows={1} value={input} aria-label="Message" enterKeyHint="send" placeholder={draft ? "Change something, or say it's done…" : main ? "Tell your agent what you need…" : "Message this channel…"}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !mobile) { e.preventDefault(); send(); } }} />
            <div className="row between">
              <div className="row" style={{ gap: 0 }}>
                {!draft && <label className="iconbtn" title="Attach text files" aria-label="Attach text files"><Icon n="clip" /><input type="file" multiple hidden onChange={(e) => { pickFiles(e.target.files); e.target.value = ""; }} /></label>}
                <MicButton v={voice} />
              </div>
              {running && !input.trim() && !files.length ? <button className="send stop" title="Stop" aria-label="Stop" onClick={stop}><Icon n="stop" size={16} /></button>
                : <button className="send" title="Send" aria-label="Send" disabled={!input.trim() && !files.length} onClick={() => send()}><Icon n="up" size={18} /></button>}
            </div>
          </div>
        </div></div>
      </div>
      {voice.sheet}
      <SidePanel open={panel} todos={todos} tick={tick} sheet={mobile} onClose={() => setPanel(false)} />
    </div>
  );
}
