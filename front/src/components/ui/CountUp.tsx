"use client";
import { animate, useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

/** A number that counts to its value (and from the old value to the new one), so a change is seen, not just read. */
export default function CountUp({ value, format = (n) => Math.round(n).toLocaleString("en"), className }: { value: number; format?: (n: number) => string; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null), from = useRef(0), still = useReducedMotion();
  useEffect(() => {
    const el = ref.current; if (!el) return;
    if (still) { el.textContent = format(value); from.current = value; return; }
    const c = animate(from.current, value, { duration: 0.9, ease: [0.16, 1, 0.3, 1], onUpdate: (v) => { el.textContent = format(v); } });
    from.current = value; return () => c.stop();
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return <span ref={ref} className={className}>{format(0)}</span>;
}
