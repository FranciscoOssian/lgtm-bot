"use client";
import { motion } from "motion/react";
import { useId } from "react";

export type SegOption<T extends string> = { value: T; label: string; tone?: "ink" | "ok" | "err" };

/** Segmented control with a sliding pill (the selected state moves instead of blinking). */
export default function Segmented<T extends string>({ options, value, onChange, label, role = "group", fill }: { options: SegOption<T>[]; value: T; onChange: (v: T) => void; label: string; role?: "group" | "tablist"; fill?: boolean }) {
  const id = useId();
  return (
    <div className={"seg2" + (fill ? " fill" : "")} role={role} aria-label={label}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button key={o.value} type="button" role={role === "tablist" ? "tab" : undefined} aria-selected={role === "tablist" ? on : undefined} aria-pressed={role === "group" ? on : undefined} className={on ? "on" : ""} onClick={() => onChange(o.value)}>
            {on && <motion.span layoutId={id} className={"pill-bg " + (o.tone ?? "ink")} transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
            <span className="lbl">{o.label}</span>
          </button>
        );
      })}
    </div>
  );
}
