"use client";
import { motion } from "motion/react";
import Icon from "@/components/Icons";

export type StepState = "done" | "active" | "wait" | "fail";
export type TrailStep = { icon: string; label: string; state: StepState };

/** Steps as circles joined by a line. The line fills as steps complete, the active circle breathes. Label is a tooltip/aria only: the shape carries the meaning. */
export function StepTrail({ steps }: { steps: TrailStep[] }) {
  const done = steps.filter((s) => s.state === "done").length;
  return (
    <ol className="xtrail" aria-label="Progress">
      {steps.map((s, i) => (
        <li key={i} className={s.state} title={s.label} aria-label={`${s.label}: ${s.state}`}>
          {i > 0 && <span className="xline"><motion.i initial={false} animate={{ scaleX: i <= done ? 1 : 0 }} transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }} /></span>}
          <span className="xnode"><Icon n={s.state === "done" ? "check" : s.state === "fail" ? "x" : s.icon} size={16} /></span>
        </li>
      ))}
    </ol>
  );
}

export type RunDot = "ok" | "err" | "run" | "skip";
/** The last runs as dots, oldest to newest; the newest is larger. Reads at a glance: all green = healthy. */
export function RunStrip({ runs, empty = "No runs yet" }: { runs: RunDot[]; empty?: string }) {
  if (!runs.length) return <span className="xs">{empty}</span>;
  return <span className="xstrip" role="img" aria-label={`Last ${runs.length} runs: ${runs.filter((r) => r === "ok").length} ok, ${runs.filter((r) => r === "err").length} failed`}>{runs.map((r, i) => <motion.i key={i} className={r + (i === runs.length - 1 ? " last" : "")} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: i * 0.025, type: "spring", stiffness: 500, damping: 30 }} />)}</span>;
}
