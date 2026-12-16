"use client";
import { useEffect, useRef } from "react";

/** Live level bars. `level` is read through a ref each frame, so React does not re-render at 60 fps. Idle = flat; reduced-motion = static bars. */
export default function Wave({ level, bars = 5 }: { level: React.RefObject<number>; bars?: number }) {
  const els = useRef<HTMLElement[]>([]);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { els.current.forEach((e) => e && (e.style.transform = "scaleY(.55)")); return; }
    let raf = 0, t = 0;
    const tick = () => {
      t += 1;
      const l = Math.min(1, level.current ?? 0);
      els.current.forEach((e, i) => { if (e) e.style.transform = `scaleY(${(0.18 + l * (0.55 + 0.45 * Math.sin(t / 5 + i * 1.3) ** 2)).toFixed(3)})`; });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [level]);
  return <span className="xwave" aria-hidden>{Array.from({ length: bars }, (_, i) => <i key={i} ref={(e) => { if (e) els.current[i] = e; }} />)}</span>;
}
