"use client";
import { motion } from "motion/react";
import { useId } from "react";
import Icon from "@/components/Icons";

export type Rule = "allow" | "ask" | "block";
const OPT: { v: Rule; icon: string; label: string }[] = [{ v: "allow", icon: "check", label: "Do it" }, { v: "ask", icon: "hand", label: "Ask me" }, { v: "block", icon: "ban", label: "Never" }];

/** Three-state autonomy control told by icon + color, not words: check (green) = do it, hand (amber, "needs you") = ask me, ban (red) = never. The pill slides. */
export default function Tri({ value, onChange, label }: { value: Rule; onChange: (v: Rule) => void; label: string }) {
  const id = useId();
  return (
    <div className="xtri" role="radiogroup" aria-label={label}>
      {OPT.map((o) => (
        <button key={o.v} type="button" role="radio" aria-checked={value === o.v} aria-label={o.label} title={o.label} className={value === o.v ? "on " + o.v : ""} onClick={() => onChange(o.v)}>
          {value === o.v && <motion.span layoutId={id} className={"bg " + o.v} transition={{ type: "spring", stiffness: 520, damping: 38 }} />}
          <Icon n={o.icon} size={17} />
        </button>
      ))}
    </div>
  );
}
export const ruleWords: Record<Rule, string> = { allow: "Does it on its own", ask: "Asks you first", block: "Never does it" };
