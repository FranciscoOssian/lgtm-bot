"use client";
import { motion } from "motion/react";

export type BarPart = { key: string; value: number; label: string };
/** One stacked bar for a total split in parts (usage by model). Widths animate in; the parts are named by the legend, never by raw numbers. */
export default function Bar({ parts, total }: { parts: BarPart[]; total: number }) {
  return (
    <div className="xbar" role="img" aria-label={parts.map((p) => `${p.label} ${Math.round((p.value / Math.max(1, total)) * 100)}%`).join(", ")}>
      {parts.map((p, i) => <motion.i key={p.key} className={"s" + (i % 5)} initial={{ width: 0 }} animate={{ width: `${(p.value / Math.max(1, total)) * 100}%` }} transition={{ duration: 0.6, delay: i * 0.05, ease: [0.16, 1, 0.3, 1] }} title={p.label} />)}
    </div>
  );
}
