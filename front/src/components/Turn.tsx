"use client";
import { AnimatePresence, motion } from "motion/react";
import { Fragment, useEffect, useRef, useState } from "react";
import { fmtCost } from "@/lib/api";
import type { Msg, ToolCall } from "@/lib/types";
import Icon from "./Icons";
import Decide from "./Decide";
import Markdown from "./Markdown";
import { canRemember, kindOf, stateOf, target } from "./steps";
import ConnectorCard, { cardIds } from "./ConnectorCard";
import AgentChip, { agentIdOf } from "./agents/AgentChip";
import { useAgents } from "@/lib/agents";
import Spinner, { DrawCheck, useElapsed } from "./ui/Spinner";

type Decision = "allow" | "allow_session" | "deny";
const blank = (s?: string | null) => !s || !s.trim();

const STOP: Record<string, { icon: string; title: string }> = {
  max_iterations: { icon: "repeat", title: "Hit the step limit before answering" },
  timeout: { icon: "timer", title: "Ran out of time before answering" },
  token_budget: { icon: "gauge", title: "Used its token budget before answering" },
  cancelled: { icon: "pause", title: "You stopped it" },
  error: { icon: "alert", title: "Something failed before it could answer" },
  no_reply: { icon: "alert", title: "Finished without a reply" },
};

type Step = { key: string; kind: "think" | "say" | "tool"; icon: string; state?: string; text: string; call?: ToolCall; body?: string };

/** The collapsed line: one node per step on a thread. New steps pop in (movement = progress), colour = state. */
function Trail({ steps, live }: { steps: Step[]; live: boolean }) {
  const tools = steps.filter((s) => s.kind === "tool");
  const MAX = 9, hidden = Math.max(0, tools.length - MAX), shown = tools.slice(-MAX);
  return (
    <span className="xtrail2" aria-hidden>
      {hidden > 0 && <em>+{hidden}</em>}
      {shown.map((s, i) => {
        // a step about an agent shows its face; starting one is the face alone
        const agent = agentIdOf(s.call), born = s.call?.name === "spawn_agent";
        return (
          <Fragment key={s.key}>
            {!(agent && born) && (
              <motion.i className={"n " + (s.state === "run" && !live ? "" : s.state ?? "")} initial={{ scale: 0, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 600, damping: 26, delay: i === shown.length - 1 ? 0 : 0 }}>
                <Icon n={s.icon} size={11} />
              </motion.i>
            )}
            {agent && <motion.i className="n face" data-agent-chip={born ? agent : undefined} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 520, damping: 18 }}><AgentChip id={agent} /></motion.i>}
          </Fragment>
        );
      })}
    </span>
  );
}

function StepRow({ s }: { s: Step }) {
  const [open, setOpen] = useState(false);
  const { open: showAgent } = useAgents(), agent = agentIdOf(s.call);
  const detail = s.kind === "tool" ? [JSON.stringify(s.call?.args ?? {}, null, 2), s.call?.result != null ? `→ ${s.call.result}` : ""].filter(Boolean).join("\n\n") : s.body ?? "";
  return (
    <li className={"xstep " + s.kind + " " + (s.state ?? "")}>
      <button onClick={() => setOpen(!open)} aria-expanded={open} disabled={!detail}>
        <span className="lead">{s.state === "run" ? <Spinner size={14} /> : <Icon n={s.icon} size={14} />}{s.state === "err" && <i className="bad" />}</span>
        <span className="tx clip">{s.text}</span>
      </button>
      {agent && <button className="xopen" onClick={() => showAgent(agent)} aria-label="Open this agent"><AgentChip id={agent} size={20} /><Icon n="panel" size={14} /></button>}
      <AnimatePresence initial={false}>
        {open && <motion.pre initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2 }}>{detail}</motion.pre>}
      </AnimatePresence>
    </li>
  );
}

/** What needs you, outside every fold: scrolls itself into view, then the shared decision card. */
function Ask({ call, onApprove }: { call: ToolCall; onApprove: (id: string, d: Decision) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setTimeout(() => ref.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }), 80); return () => clearTimeout(t); }, []);
  const k = kindOf(call), isCmd = call.name === "bash";
  return <div ref={ref} style={{ scrollMarginBottom: 16 }}><Decide icon={k.icon} verb={k.verb} target={isCmd ? undefined : target(call)} cmd={isCmd ? String((call.args as { command?: string }).command ?? "") : undefined} sub={call.reason || undefined} session={canRemember(call)} onDecide={(d) => onApprove(call.id, d)} /></div>;
}

/**
 * One assistant turn = every model round between two user messages. The thread shows the answer.
 * The work is one line: a trail of step nodes that grows while it works. Tap it for the steps, tap a step for its detail.
 * Anything that needs you is a separate card under it, never inside a fold.
 */
export default function Turn({ rounds, live, last, onApprove, onRetry, onContinue, onSend }: {
  rounds: Msg[]; live: boolean; last: boolean; onApprove: (id: string, d: Decision) => void; onRetry?: () => void; onContinue?: () => void; onSend?: (text: string) => void;
}) {
  const [open, setOpen] = useState(false), [why, setWhy] = useState(false);
  const calls: ToolCall[] = rounds.flatMap((r) => r.tool_calls);
  const end = rounds[rounds.length - 1];
  const answer = end && !blank(end.text) && (end.tool_calls.length === 0 || !live) ? end : null;
  const steps: Step[] = rounds.flatMap((r) => [
    ...(!blank(r.reasoning) ? [{ key: r.id + "t", kind: "think" as const, icon: "sparkle", text: "Thinking", body: r.reasoning }] : []),
    ...(r !== answer && !blank(r.text) ? [{ key: r.id + "s", kind: "say" as const, icon: "msg", text: r.text.replace(/\s+/g, " ").trim(), body: r.text }] : []),
    ...r.tool_calls.map((c) => ({ key: c.id, kind: "tool" as const, icon: kindOf(c).icon, state: stateOf(c), text: `${kindOf(c).verb} ${target(c)}`.trim(), call: c })),
  ]);
  const asks = calls.filter((c) => c.awaiting);
  const cards = calls.filter((c) => c.name === "suggest_connector" && !c.is_error).map((c) => ({ id: c.id, ids: cardIds(c.result) })).filter((c) => c.ids.length);
  const failed = calls.filter((c) => c.is_error).length;
  const secs = useElapsed(live);
  const stop = !live ? (end?.usage?.stop ?? (answer ? null : !(end?.tool_calls?.length) && rounds.some((r) => (r.usage?.input ?? 0) > 0) ? "no_reply" : null)) : null;
  const usage = rounds.reduce((a, r) => ({ input: a.input + (r.usage?.input ?? 0), output: a.output + (r.usage?.output ?? 0), cached: a.cached + (r.usage?.cached ?? 0), cost: a.cost + (r.usage?.cost ?? 0) }), { input: 0, output: 0, cached: 0, cost: 0 });
  const background = rounds.some((r) => r.model === "background");
  const toolN = calls.length;
  const label = live ? (asks.length ? "Waiting for you" : toolN ? `Working, ${toolN} steps so far` : "Thinking") : `Worked, ${toolN} steps${failed ? `, ${failed} failed` : ""}`;

  return (
    <motion.div className="amsg" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}>
      {background && <div className="bg-badge"><i />Worked on this in the background</div>}
      {(steps.length > 0 || live) && (
        <div className={"xturn" + (open ? " open" : "")}>
          <button className="xturn-h" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={`${label}. ${open ? "Hide" : "Show"} steps`} disabled={steps.length === 0}>
            <span className="xturn-ic">
              <AnimatePresence mode="popLayout" initial={false}>
                <motion.span key={live ? (asks.length ? "w" : "r") : failed ? "f" : "d"} initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.4, opacity: 0 }} style={{ display: "grid" }}>
                  {live ? (asks.length ? <Icon n="hand" size={15} /> : <Spinner size={15} />) : failed ? <Icon n="alert" size={15} /> : <DrawCheck size={15} />}
                </motion.span>
              </AnimatePresence>
            </span>
            <Trail steps={steps} live={live} />
            {live && secs >= 3 && <em>{secs}s</em>}
            {steps.length > 0 && <motion.span className="caret" animate={{ rotate: open ? 90 : 0 }}><Icon n="chev" size={14} /></motion.span>}
          </button>
          <AnimatePresence initial={false}>
            {open && (
              <motion.div key="b" style={{ overflow: "hidden" }} initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.24, ease: [0.16, 1, 0.3, 1] }}>
                <ol className="xsteps">{steps.map((s) => <StepRow key={s.key} s={s} />)}</ol>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      )}
      <AnimatePresence>{asks.map((c) => <Ask key={c.id} call={c} onApprove={onApprove} />)}</AnimatePresence>
      {answer && <Markdown text={answer.text} />}
      {cards.map((c) => <ConnectorCard key={c.id} ids={c.ids} onConnected={(name) => last && onSend?.(`Connected ${name}. Go on.`)} />)}
      {stop && STOP[stop] && (
        <div className="xstop" role="status">
          <button className="why" onClick={() => setWhy(!why)} disabled={!end?.usage?.stop_detail} aria-expanded={why}><Icon n={STOP[stop].icon} size={16} /><span>{STOP[stop].title}</span>{end?.usage?.stop_detail && <Icon n="down" size={14} />}</button>
          {last && (onContinue || onRetry) && <span className="row" style={{ marginLeft: "auto", gap: 6 }}>
            {onContinue && stop !== "error" && <button className="btn sm" onClick={onContinue}>Continue</button>}
            {onRetry && <button className="btn sm" onClick={onRetry}><Icon n="retry" size={14} />Retry</button>}
          </span>}
          {why && end?.usage?.stop_detail && <code className="detail">{end.usage.stop_detail}</code>}
        </div>
      )}
      {!live && (answer || usage.input > 0) && (
        <div className="meta">
          {answer && <button onClick={() => navigator.clipboard.writeText(answer.text)}><Icon n="copy" size={14} />Copy</button>}
          {last && onRetry && !stop && !background && <button onClick={onRetry}><Icon n="retry" size={14} />Retry</button>}
          {usage.input > 0 && <><span>{end?.model}</span><span>{usage.input} in · {usage.output} out{usage.cached ? ` · ${usage.cached} cached` : ""}</span><span>{fmtCost(usage.cost)}</span></>}
        </div>
      )}
    </motion.div>
  );
}
