"use client";
import { AnimatePresence, motion, useDragControls } from "motion/react";
import { useEffect, useState } from "react";
import { api, type S } from "@/lib/api";
import { useAgents } from "@/lib/agents";
import Icon from "@/components/Icons";
import AgentDots, { agentShape } from "@/components/ui/AgentDots";
import { fmtTokens, toolLabel } from "./activity";

const EASE = [0.16, 1, 0.3, 1] as const;
const STATUS = { running: "Running", done: "Done", failed: "Failed", cancelled: "Stopped" };

function Body({ a, onClose }: { a: S["AgentDetail"]; onClose: () => void }) {
  const running = a.status === "running";
  const stop = () => api.post("/api/agents/{agent_id}/stop", { path: { agent_id: a.id } }).catch(() => {}).finally(() => window.dispatchEvent(new Event("agents-changed")));
  return (
    <>
      <header className="xap-head">
        <AgentDots shape={agentShape(a.shape)} size={44} state={!running || a.idle ? "paused" : a.needs_you ? "waiting" : "working"} />
        <div className="grow"><b className="clip">{a.title}</b><span>{a.needs_you ? "Needs you" : STATUS[a.status]} · {fmtTokens(a.tokens)} tokens</span></div>
        <button className="iconbtn" aria-label="Close agent" onClick={onClose}><Icon n="x" /></button>
      </header>
      <div className="xap-body">
        <h4>Goal</h4>
        <p className="xap-goal">{a.goal}</p>
        <h4>Steps</h4>
        <ol className="xap-steps">
          <AnimatePresence initial={false}>
            {a.steps.map((s) => {
              const l = s.kind === "tool" ? toolLabel(s.name ?? "", s.args ?? {}) : s.kind === "message" ? { icon: "send", text: `From Agent: ${s.text}` } : { icon: "msg", text: s.text };
              return (
                <motion.li key={s.id} layout className={`${s.kind} ${s.state}`} initial={{ x: 26, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.34, ease: EASE }} title={l.text}>
                  <span className="lead"><Icon n={s.state === "run" ? "spin" : s.state === "err" ? "alert" : l.icon} size={14} /></span>
                  <span className={s.kind === "report" ? "tx" : "tx clip"}>{l.text}</span>
                </motion.li>
              );
            })}
          </AnimatePresence>
          {a.steps.length === 0 && <li className="empty">Thinking about the first step…</li>}
        </ol>
      </div>
      {running && <button className="xap-stop" onClick={stop}><Icon n="stop" size={13} />Stop</button>}
    </>
  );
}

/** A window on one agent: what it was asked and what it has done. Look, or stop it: talking goes through your chat. */
export default function AgentPanel() {
  const { openId, open, agents } = useAgents();
  const [detail, setDetail] = useState<S["AgentDetail"] | null>(null);
  const [mobile, setMobile] = useState(false);
  const drag = useDragControls();
  useEffect(() => { const q = matchMedia("(max-width:800px)"); const f = () => setMobile(q.matches); f(); q.addEventListener("change", f); return () => q.removeEventListener("change", f); }, []);
  const status = agents.find((a) => a.id === openId)?.status;
  useEffect(() => {
    if (!openId) return;
    let alive = true;
    const load = () => api.get("/api/agents/{agent_id}", { path: { agent_id: openId } }).then((d) => { if (alive) setDetail(d); }).catch(() => { if (alive) open(null); });
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 1500);
    return () => { alive = false; clearInterval(t); };
  }, [openId, status, open]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && open(null); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [open]);

  const shown = openId && detail?.id === openId ? detail : null;
  const close = () => open(null);
  return (
    <AnimatePresence>
      {openId && (mobile ? (
        <motion.div key="m" className="xap-wrap">
          <motion.div className="xap-scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close} />
          <motion.aside className="xap sheet" role="dialog" aria-label="Agent" initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={{ type: "spring", stiffness: 380, damping: 38 }}
            drag="y" dragControls={drag} dragListener={false} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0, bottom: 0.6 }} onDragEnd={(_, i) => { if (i.offset.y > 90 || i.velocity.y > 500) close(); }}>
            <div className="sheethead" onPointerDown={(e) => drag.start(e)}><i /></div>
            {shown && <Body a={shown} onClose={close} />}
          </motion.aside>
        </motion.div>
      ) : (
        <motion.aside key="d" className="xap" aria-label="Agent" initial={{ width: 0 }} animate={{ width: 340 }} exit={{ width: 0 }} transition={{ duration: 0.38, ease: EASE }}>
          <div className="xap-in">{shown && <Body a={shown} onClose={close} />}</div>
        </motion.aside>
      ))}
    </AnimatePresence>
  );
}
