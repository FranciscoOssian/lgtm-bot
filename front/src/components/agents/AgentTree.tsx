"use client";
import { AnimatePresence, animate, motion, useReducedMotion } from "motion/react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useAgents, type LiveAgent } from "@/lib/agents";
import Icon from "@/components/Icons";
import AgentDots, { agentShape, type DotsState } from "@/components/ui/AgentDots";
import CountUp from "@/components/ui/CountUp";
import { activityOf, clock, fmtTokens, HIGHLIGHT_MS } from "./activity";

const ROW = 44, INDENT = 24;
const EASE = [0.16, 1, 0.3, 1] as const;

/** Depth-first, so every child sits right under its parent. */
function ordered(agents: LiveAgent[], root: string): LiveAgent[] {
  const walk = (parent: string): LiveAgent[] => agents.filter((a) => a.parent_id === parent).flatMap((a) => [a, ...walk(a.id)]);
  return walk(root);
}

export const agentsOf = (agents: LiveAgent[], root: string) => ordered(agents, root);

const faceState = (a: LiveAgent, now: number): DotsState =>
  a.status !== "running" || a.idle ? "paused" : a.needs_you || now - a.toldNow < HIGHLIGHT_MS || now - a.askedNow < 1200 ? "waiting" : "working";

const elbowX = (depth: number) => 14 + (depth - 1) * INDENT;
/** The connector from a parent down to one row: a vertical line with a rounded turn into the face. */
function elbow(rows: LiveAgent[], i: number): string {
  const a = rows[i], x = elbowX(a.depth), cy = i * ROW + ROW / 2;
  const p = rows.findIndex((r) => r.id === a.parent_id);
  const from = p < 0 ? 0 : p * ROW + ROW / 2 + 14;
  return `M${x} ${from}V${cy - 8}Q${x} ${cy} ${x + 8} ${cy}H${x + 13}`;
}
/** The whole road from the channel to a row: what a message travels. */
function road(rows: LiveAgent[], i: number): string {
  const p = rows.findIndex((r) => r.id === rows[i].parent_id);
  return p < 0 ? elbow(rows, i) : `${road(rows, p)} ${elbow(rows, i)}`;
}

/** A message seen travelling along the tree: down to the agent for news, down and back for a question. */
function Pulse({ d, back, stamp }: { d: string; back: boolean; stamp: number }) {
  const path = useRef<SVGPathElement>(null), dots = useRef<SVGGElement>(null), still = useReducedMotion();
  useEffect(() => {
    const p = path.current, g = dots.current;
    if (!p || !g || still || !stamp || Date.now() - stamp > 2000) return;
    const len = p.getTotalLength();
    const c = animate(0, back ? 2 : 1, {
      duration: back ? 1.3 : 0.8, ease: "easeInOut",
      onUpdate: (v) => {
        const q = v <= 1 ? v : 2 - v, dir = v <= 1 ? 1 : -1;
        g.style.opacity = "1";
        [...g.children].forEach((el, j) => { const at = p.getPointAtLength(len * Math.min(1, Math.max(0, q - dir * j * 0.045))); el.setAttribute("cx", String(at.x)); el.setAttribute("cy", String(at.y)); });
      },
      onComplete: () => { g.style.opacity = "0"; },
    });
    return () => { c.stop(); g.style.opacity = "0"; };
  }, [stamp]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <path ref={path} d={d} fill="none" stroke="none" />
      <g ref={dots} style={{ opacity: 0 }}>{[0, 1, 2, 3, 4].map((j) => <circle key={j} className={j ? "xpulse-tail" : "xpulse-head"} r={5 - j * 0.8} style={{ opacity: 1 - j * 0.18 }} />)}</g>
    </>
  );
}

function Row({ a, now, hidden, selected, onOpen }: { a: LiveAgent; now: number; hidden: boolean; selected: boolean; onOpen: () => void }) {
  const act = activityOf(a, now);
  const running = a.status === "running", loud = running && act.tone === "signal";
  const size = a.needs_you ? 28 : 24;
  const stop = (e: React.MouseEvent) => { e.stopPropagation(); api.post("/api/agents/{agent_id}/stop", { path: { agent_id: a.id } }).catch(() => {}).finally(() => window.dispatchEvent(new Event("agents-changed"))); };
  return (
    <motion.li className={"xag" + (loud ? " loud" : "") + (selected ? " sel" : "") + (running ? "" : " over")} data-status={a.status}
      initial={{ height: 0, opacity: 0, x: -14 }} animate={{ height: ROW, opacity: 1, x: 0 }} exit={{ height: 0, opacity: 0, x: -14 }} transition={{ duration: 0.42, ease: EASE }}>
      <button className="xag-hit" style={{ marginLeft: elbowX(a.depth) + 12 }} onClick={onOpen} aria-label={`${a.title}: ${act.text}`}>
        <span className="xag-face" data-agent-slot={a.id}>
          {a.todos_total > 0 && running && (
            <svg className="xag-ring" viewBox="0 0 34 34" aria-hidden><circle cx="17" cy="17" r="15.5" /><motion.circle cx="17" cy="17" r="15.5" className="done" initial={{ pathLength: 0 }} animate={{ pathLength: a.todos_done / a.todos_total }} transition={{ duration: 0.6, ease: EASE }} /></svg>
          )}
          {a.needs_you && <i className="xag-halo" aria-hidden />}
          <motion.span style={{ display: "grid" }} initial={false} animate={hidden ? { scale: 0, opacity: 0 } : { scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 520, damping: 18 }}>
            <AgentDots shape={agentShape(a.shape)} size={size} state={faceState(a, now)} />
          </motion.span>
          <AnimatePresence>
            {a.status === "done" && [0, 1].map((j) => (
              <motion.b key={j} className="xag-z" aria-hidden initial={{ opacity: 0, x: 0, y: 0 }} animate={{ opacity: [0, 1, 0], x: 11, y: -13 }} exit={{ opacity: 0 }} transition={{ duration: 1.3, repeat: Infinity, delay: j * 0.65 }}>z</motion.b>
            ))}
          </AnimatePresence>
        </span>
        <span className="xag-tx">
          <b className="clip">{a.title}</b>
          <span className={"xag-now " + act.tone}>
            <AnimatePresence mode="popLayout" initial={false}>
              <motion.span key={act.key} className="clip" initial={{ y: 9, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -9, opacity: 0 }} transition={{ duration: 0.26, ease: EASE }}>
                <Icon n={act.icon} size={11} /> {act.text}
              </motion.span>
            </AnimatePresence>
          </span>
        </span>
      </button>
      {running
        ? <span className="xag-end"><time>{clock(now - Date.parse(a.created_at))}</time><button className="xag-stop" onClick={stop} aria-label={`Stop ${a.title}`} title="Stop"><Icon n="stop" size={11} /></button></span>
        : <motion.span className={"xag-end " + act.tone} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 560, damping: 18 }}><Icon n={act.icon} size={13} /></motion.span>}
    </motion.li>
  );
}

/** The drawer under a chat: who is working for it, like folders in a file tree. */
export default function AgentTree({ root, open }: { root: string; open: boolean }) {
  const { agents, flying, openId, open: show, mainId } = useAgents();
  const router = useRouter();
  const rows = ordered(agents, root);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!rows.length) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [rows.length, agents]);

  const running = rows.filter((a) => a.status === "running").length;
  const tokens = rows.reduce((n, a) => n + a.tokens, 0);
  return (
    <AnimatePresence initial={false}>
      {open && rows.length > 0 && (
        <motion.div className="xtree" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.34, ease: EASE }}>
          <div className="xtree-body">
            <svg className="xtree-wires" width="100%" height={rows.length * ROW} aria-hidden>
              {rows.map((a, i) => <motion.path key={a.id} className="wire" initial={{ pathLength: 0, d: elbow(rows, i) }} animate={{ pathLength: 1, d: elbow(rows, i) }} transition={{ duration: 0.5, ease: EASE }} />)}
              {rows.map((a, i) => <Pulse key={"m" + a.id} d={road(rows, i)} back={false} stamp={a.toldNow} />)}
              {rows.map((a, i) => <Pulse key={"q" + a.id} d={road(rows, i)} back stamp={a.askedNow} />)}
            </svg>
            <ul aria-label="Agents working for this chat">
              <AnimatePresence initial={false}>
                {rows.map((a) => <Row key={a.id} a={a} now={now} hidden={flying.has(a.id)} selected={openId === a.id}
                  onOpen={() => {
                    // the approval card lives in the chat: take the user to it; anything else opens the read-only window
                    if (a.needs_you) { show(null); router.push(a.root_id === mainId ? "/chat" : `/c/${a.root_id}`); } else show(a.id);
                    window.dispatchEvent(new Event("close-drawer"));
                  }} />)}
              </AnimatePresence>
            </ul>
          </div>
          <div className="xtree-foot">{running} running · <CountUp value={tokens} format={fmtTokens} /> tokens</div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** What a chat row shows about its agents: a count and a chevron when open, stacked faces when closed. */
export function AgentToggle({ root, open, onToggle }: { root: string; open: boolean; onToggle: () => void }) {
  const { agents, flying } = useAgents();
  const rows = ordered(agents, root);
  if (!rows.length) return null;
  const need = rows.some((a) => a.needs_you), now = Date.now();
  return (
    <button className={"xtoggle" + (need ? " need" : "")} onClick={onToggle} aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} ${rows.length} agents${need ? ", one needs you" : ""}`}>
      {open ? (
        <><em>{rows.filter((a) => a.status === "running").length || ""}</em><motion.span animate={{ rotate: 90 }} initial={{ rotate: 0 }} style={{ display: "grid" }}><Icon n="chev" size={14} /></motion.span></>
      ) : (
        <span className="xfaces">
          <AnimatePresence initial={false}>
            {rows.slice(-4).map((a) => (
              <motion.span key={a.id} initial={{ scale: 0 }} animate={{ scale: flying.has(a.id) ? 0 : 1 }} exit={{ scale: 0 }} transition={{ type: "spring", stiffness: 520, damping: 20 }}>
                <AgentDots shape={agentShape(a.shape)} size={18} state={faceState(a, now)} />
              </motion.span>
            ))}
          </AnimatePresence>
        </span>
      )}
    </button>
  );
}
