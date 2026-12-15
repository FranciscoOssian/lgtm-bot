"use client";
import { motion } from "motion/react";

/** Ring that fills as steps complete; pulses while the agent is working. Replaces the "Progress 2/5" text. */
export default function ProgressRing({ done, total, running, size = 36, children }: { done: number; total: number; running?: boolean; size?: number; children?: React.ReactNode }) {
  const r = 15, c = 2 * Math.PI * r, f = total ? done / total : 0;
  return (
    <span style={{ position: "relative", width: size, height: size, display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
      <svg viewBox="0 0 36 36" width={size} height={size} style={{ position: "absolute", inset: 0, transform: "rotate(-90deg)" }} aria-hidden>
        <circle cx="18" cy="18" r={r} fill="none" stroke="var(--line)" strokeWidth="2.5" />
        {total > 0 && <motion.circle cx="18" cy="18" r={r} fill="none" stroke="var(--accent)" strokeWidth="2.5" strokeLinecap="round" strokeDasharray={c} initial={false} animate={{ strokeDashoffset: c * (1 - f) }} transition={{ type: "spring", stiffness: 120, damping: 20 }} />}
      </svg>
      {running && <motion.span aria-hidden style={{ position: "absolute", inset: 0, borderRadius: "50%", border: "2px solid var(--accent)" }} initial={{ scale: 1, opacity: 0.5 }} animate={{ scale: 1.35, opacity: 0 }} transition={{ duration: 1.5, repeat: Infinity, ease: "easeOut" }} />}
      {children}
    </span>
  );
}
