"use client";
import { motion } from "motion/react";
import { useId, useRef } from "react";
import { useScrollEdges } from "@/lib/hooks/useScrollEdges";
import Icon from "@/components/Icons";

export type ChipOpt = { value: string; label: string; icon?: string; count?: number };

/** Filter chips. They wrap onto a second line so every option is visible (a few options never need a scrollbar); `scroll` keeps one swipeable row; the selected chip's fill slides to the next one. */
export default function Chips({ options, value, onChange, label, scroll }: { options: ChipOpt[]; value: string; onChange: (v: string) => void; label: string; scroll?: boolean; wrap?: boolean }) {
  const id = useId(), ref = useRef<HTMLDivElement>(null);
  useScrollEdges(ref, "x");
  return (
    <div ref={ref} className={"xchips" + (scroll ? "" : " wrap")} role="tablist" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" aria-selected={value === o.value} className={value === o.value ? "on" : ""} onClick={() => onChange(o.value)}>
          {value === o.value && <motion.span layoutId={id} className="bg" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
          {o.icon && <Icon n={o.icon} size={16} />}<span>{o.label}</span>{o.count != null && <em>{o.count}</em>}
        </button>
      ))}
    </div>
  );
}
