"use client";
import { motion } from "motion/react";
import { useEffect, useState } from "react";

/** Seconds since `on` became true (0 while off). Lets a wait show that time is passing. */
export function useElapsed(on: boolean) {
  const [s, setS] = useState(0);
  useEffect(() => {
    if (!on) { setS(0); return; }
    const t0 = Date.now(), id = setInterval(() => setS(Math.floor((Date.now() - t0) / 1000)), 250);
    return () => clearInterval(id);
  }, [on]);
  return s;
}

/**
 * The only loading indicator. It ALWAYS moves: a still spinner reads as "frozen".
 * CSS animation (runs even while JS is busy). The arc spins and breathes (length changes), so even a single frame shows it is mid-motion.
 * Reduced motion: slower, no length change, but never stopped (a wait indicator is essential motion).
 * With `count`, after 3 s a seconds counter appears beside it: proof that time is passing and how much.
 */
export default function Spinner({ size = 18, count = false, className }: { size?: number; count?: boolean; className?: string }) {
  const secs = useElapsed(count);
  const r = 9, c = +(2 * Math.PI * r).toFixed(2);
  return (
    <span className={"xspin" + (className ? " " + className : "")} data-spinner data-essential role="progressbar" aria-label="Working" aria-busy>
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" style={{ ["--c" as string]: c }}>
        <circle cx="12" cy="12" r={r} stroke="currentColor" strokeOpacity=".18" strokeWidth="2.5" />
        <circle className="arc" cx="12" cy="12" r={r} stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeDasharray={c} />
      </svg>
      {count && secs >= 3 && <motion.em initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }}>{secs}s</motion.em>}
    </span>
  );
}

/** A check mark that draws itself: the transition from "working" to "done" is a movement, not a swap. */
export function DrawCheck({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" data-essential aria-hidden>
      <motion.path d="M5 12.5l4.5 4.5L19 7.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"
        initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }} />
    </svg>
  );
}
