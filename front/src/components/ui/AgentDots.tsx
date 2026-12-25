"use client";
import { motion, useReducedMotion } from "motion/react";
import { useId, useMemo } from "react";

/** Animated "dot" face of the agent. State is told by motion, not by text:
 *  idle = floats and blinks · working = wobbles, eyes dart back and forth · waiting = wide eyes, small hop (needs you) · paused = eyes closed, still, desaturated.
 *  Shapes are generated from polar curves (original geometry). */
export type DotsState = "idle" | "working" | "waiting" | "paused";
export type DotsShape = "flower" | "scallop" | "squircle" | "pebble" | "clover" | "star";
/** Faces for background agents, in order; "flower" stays the main agent's own. */
export const AGENT_SHAPES: DotsShape[] = ["squircle", "clover", "scallop", "star", "pebble"];
export const agentShape = (index: number) => AGENT_SHAPES[index % AGENT_SHAPES.length];

function path(shape: DotsShape): string {
  const pts: string[] = [], N = 160;
  for (let i = 0; i < N; i++) {
    const t = (i / N) * Math.PI * 2;
    let r: number, x: number, y: number;
    if (shape === "squircle") { const c = Math.cos(t), s = Math.sin(t); r = 1 / Math.pow(Math.pow(Math.abs(c), 4) + Math.pow(Math.abs(s), 4), 0.25); x = 38 * r * c; y = 38 * r * s; }
    else {
      r = shape === "flower" ? 1 + 0.13 * Math.cos(5 * t) : shape === "scallop" ? 1 + 0.05 * Math.cos(9 * t) : shape === "clover" ? 1 + 0.17 * Math.cos(3 * t - (Math.PI * 3) / 2)
        : shape === "star" ? 1 + 0.1 * Math.cos(4 * t) : 1 + 0.05 * Math.cos(2 * t + 1) + 0.04 * Math.cos(3 * t);
      const R = shape === "flower" || shape === "star" ? 35 : shape === "clover" ? 34 : 38; x = R * r * Math.cos(t); y = R * r * Math.sin(t);
    }
    pts.push(`${i ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`);
  }
  return pts.join("") + "Z";
}

export default function AgentDots({ state = "idle", shape = "flower", size = 32, className }: { state?: DotsState; shape?: DotsShape; size?: number; className?: string }) {
  const still = useReducedMotion();
  const uid = useId().replace(/:/g, "");
  const d = useMemo(() => path(shape), [shape]);
  const paused = state === "paused", waiting = state === "waiting", working = state === "working";
  const body = still ? {} : working ? { rotate: [-4, 4, -4], scale: [1, 1.04, 1] } : waiting ? { y: [0, -7, 0, -3, 0] } : paused ? {} : { y: [0, -2, 0] };
  const bodyT = working ? { duration: 1.5, repeat: Infinity, ease: "easeInOut" as const } : waiting ? { duration: 1.9, repeat: Infinity, ease: "easeOut" as const } : { duration: 5, repeat: Infinity, ease: "easeInOut" as const };
  const look = still ? {} : working ? { x: [-5, 5, -5] } : waiting ? {} : paused ? {} : { x: [0, 2.5, -2.5, 0] };
  const lookT = working ? { duration: 1.1, repeat: Infinity, ease: "easeInOut" as const } : { duration: 8, repeat: Infinity, ease: "easeInOut" as const };
  const blink = still || paused ? {} : { scaleY: [1, 1, 0.08, 1] };
  const eyeScale = paused ? 0.1 : 1;
  return (
    <svg viewBox="-50 -50 100 100" width={size} height={size} className={className} role="img" aria-label={`Agent: ${state}`} style={{ overflow: "visible", filter: paused ? "grayscale(.85)" : undefined, opacity: paused ? 0.7 : 1 }}>
      <defs>
        <radialGradient id={`g${uid}`} cx="35%" cy="28%" r="85%"><stop offset="0" stopColor="color-mix(in srgb, var(--accent) 70%, white)" /><stop offset="1" stopColor="var(--accent)" /></radialGradient>
      </defs>
      {waiting && !still && <motion.circle r="40" fill="none" stroke="var(--accent)" strokeWidth="2" initial={{ scale: 1, opacity: 0.6 }} animate={{ scale: 1.45, opacity: 0 }} transition={{ duration: 1.9, repeat: Infinity, ease: "easeOut" }} />}
      <motion.g animate={body} transition={bodyT}>
        <path d={d} fill={`url(#g${uid})`} />
        <motion.g animate={look} transition={lookT}>
          {[-12, 12].map((x) => (
            <motion.g key={x} style={{ transformBox: "fill-box", transformOrigin: "center" }} animate={blink} transition={{ duration: 4.4, repeat: Infinity, times: [0, 0.93, 0.96, 1] }}>
              <ellipse cx={x} cy={-3} rx={waiting ? 5 : 4.2} ry={(waiting ? 8 : 6.5) * eyeScale + 0.6} fill="#1a1a18" />
              {!paused && <circle cx={x + 1.4} cy={-5.4} r={1.4} fill="#fff" />}
            </motion.g>
          ))}
          {waiting ? <ellipse cx={0} cy={13} rx={3} ry={3.6} fill="#1a1a18" /> : <path d={paused ? "M-6 13 H6" : "M-7 11 Q0 17 7 11"} fill="none" stroke="#1a1a18" strokeWidth="2.6" strokeLinecap="round" />}
        </motion.g>
      </motion.g>
    </svg>
  );
}
