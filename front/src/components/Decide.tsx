"use client";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import Icon from "./Icons";
import Spinner, { DrawCheck } from "./ui/Spinner";

type D = "allow" | "deny" | "allow_session";

/**
 * The one approval card (chat and Home). The decision is a movement, not a cut:
 * the button sinks under the finger, becomes "Allowed" with a check that draws itself (or "Declined"),
 * the other option fades back, and only then the card leaves.
 */
export default function Decide({ icon, verb, target, cmd, sub, onDecide, session = true }: {
  icon: string; verb: string; target?: string; cmd?: string; sub?: string; onDecide: (d: D) => Promise<unknown> | void; session?: boolean;
}) {
  const [phase, setPhase] = useState<D | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const go = async (d: D) => {
    if (phase) return;
    setPhase(d); setErr(null);
    await new Promise((r) => setTimeout(r, 520));          // let the confirmation be seen
    setBusy(true);
    try { await onDecide(d); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); setPhase(null); }
    setBusy(false);
  };
  const allowed = phase === "allow" || phase === "allow_session", denied = phase === "deny";
  return (
    <motion.div layout className={"xask" + (phase ? " decided" : "")} role="alertdialog" aria-label={`${verb} ${target ?? ""}: needs your approval`}
      initial={{ opacity: 0, y: 18, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -10, scale: 0.96, transition: { duration: 0.22 } }}
      transition={{ type: "spring", stiffness: 420, damping: 30 }}>
      <div className="top">
        <motion.span className="lead" animate={phase ? { scale: [1, 1.12, 1] } : {}} transition={{ duration: 0.35 }}><Icon n={icon} size={20} /></motion.span>
        <span className="tx"><b>{verb}</b> {target && <span>{target}</span>}{sub && <em>{sub}</em>}</span>
        <AnimatePresence mode="popLayout" initial={false}>
          <motion.span key={phase ? "d" : "w"} className={"state" + (phase ? "" : " waiting")} initial={{ scale: 0.4, opacity: 0, rotate: -30 }} animate={{ scale: 1, opacity: 1, rotate: 0 }} exit={{ scale: 0.4, opacity: 0 }}>
            {busy ? <Spinner size={18} /> : allowed ? <DrawCheck size={20} /> : denied ? <Icon n="x" size={18} /> : <Icon n="hand" size={18} />}
          </motion.span>
        </AnimatePresence>
      </div>
      {cmd && <code className="cmd">{cmd}</code>}
      <div className="btns">
        <motion.button className={"btn primary" + (allowed ? " ok" : "")} whileTap={{ scale: 0.95 }} animate={{ opacity: denied ? 0.35 : 1 }} disabled={!!phase} onClick={() => go("allow")}>
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span key={allowed ? "a" : "i"} className="lbl" initial={{ y: 14, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -14, opacity: 0 }} transition={{ duration: 0.2 }}>
              {allowed ? <><DrawCheck size={18} />Allowed</> : <><Icon n="check" size={16} />Allow</>}
            </motion.span>
          </AnimatePresence>
        </motion.button>
        <motion.button className={"btn" + (denied ? " no" : "")} whileTap={{ scale: 0.95 }} animate={{ opacity: allowed ? 0.35 : 1 }} disabled={!!phase} onClick={() => go("deny")}>
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span key={denied ? "d" : "i"} className="lbl" initial={{ y: 14, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -14, opacity: 0 }} transition={{ duration: 0.2 }}>
              <Icon n="x" size={16} />{denied ? "Declined" : "Decline"}
            </motion.span>
          </AnimatePresence>
        </motion.button>
      </div>
      {session && !phase && <button className="always" onClick={() => go("allow_session")}>Always allow this in this chat</button>}
      {err && <div className="banner" role="alert">{err}</div>}
    </motion.div>
  );
}
