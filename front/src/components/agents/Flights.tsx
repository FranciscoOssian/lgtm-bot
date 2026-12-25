"use client";
import { animate, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useAgents } from "@/lib/agents";
import AgentDots, { agentShape } from "@/components/ui/AgentDots";

type Spot = { x: number; y: number; size: number };

function visible(el: Element | null | undefined): DOMRect | null {
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const on = r.width > 0 && r.right > 4 && r.left < window.innerWidth - 4 && r.bottom > 0 && r.top < window.innerHeight;
  return on ? r : null;
}
const spot = (r: DOMRect, size: number, dx?: number): Spot => ({ x: dx ?? r.left + r.width / 2, y: r.top + r.height / 2, size });
const find = (q: string) => [...document.querySelectorAll(q)].find((e) => visible(e));

/** Where the face jumps from (its chip in the chat) and into (its place in the drawer, or the closed drawer itself). */
function route(id: string, root: string): { from: Spot; to: Spot; into: Element | null } | null {
  const chip = visible(find(`[data-agent-chip="${id}"]`)), source = visible(find("[data-agent-source]"));
  const from = chip ? spot(chip, 22) : source ? spot(source, 22, source.left + 40) : null;
  if (!from) return null;
  const slot = visible(find(`[data-agent-slot="${id}"]`));
  if (slot) return { from, to: { x: slot.left + slot.width / 2, y: slot.top + slot.height / 2, size: 24 }, into: null };
  const home = find(`[data-agent-home="${root}"]`), h = visible(home);
  if (h) return { from, to: spot(h, 18, h.right - 24), into: home! };
  const opener = find("[data-drawer-opener]"), o = visible(opener);
  return o ? { from, to: spot(o, 14), into: opener! } : null;
}

function Flight({ id, shape, root, delay }: { id: string; shape: number; root: string; delay: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const { landed } = useAgents();
  const wait = useRef(delay); // the stagger is fixed at take-off: others landing must not restart this one
  useEffect(() => {
    let stop = () => {};
    // wait for the chip to render and the drawer row to open, so both ends are where the eye expects them
    const t = setTimeout(() => {
      const el = ref.current, r = route(id, root);
      if (!el || !r) { landed(id); return; }
      const io = (x: number) => x * x * x * (x * (6 * x - 15) + 10);
      const POP = 0.22; // share of the time spent appearing before the leap
      const back = (x: number) => 1 + 2.7 * Math.pow(x - 1, 3) + 1.7 * Math.pow(x - 1, 2);
      const c = animate(0, 1, {
        duration: 1.15, ease: "linear",
        onUpdate: (t) => {
          const q = Math.max(0, (t - POP) / (1 - POP)), born = t < POP ? back(t / POP) : 1;
          const p = io(q), arc = Math.sin(p * Math.PI);
          const size = (r.from.size * 1.25 + (r.to.size - r.from.size * 1.25) * p + arc * 24) * born;
          el.style.opacity = "1";
          el.style.transform = `translate(${r.from.x + (r.to.x - r.from.x) * p - 24}px, ${r.from.y + (r.to.y - r.from.y) * p - arc * 96 - 24}px) scale(${size / 48}) rotate(${arc * -14}deg)`;
        },
        onComplete: () => {
          el.style.opacity = "0";
          r.into?.animate([{ transform: "scale(1)" }, { transform: "scale(1.12)" }, { transform: "scale(.97)" }, { transform: "scale(1)" }], { duration: 380, easing: "ease-out" });
          landed(id);
        },
      });
      stop = () => c.stop();
    }, 420 + wait.current);
    return () => { clearTimeout(t); stop(); };
  }, [id, root, landed]);
  return <div ref={ref} className="xflight" data-flight={id}><AgentDots shape={agentShape(shape)} size={48} state="waiting" /></div>;
}

/** New agents leap out of the conversation and into their drawer. */
export default function Flights() {
  const { flying, known, landed } = useAgents();
  const still = useReducedMotion();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  useEffect(() => { if (still) flying.forEach(landed); }, [still, flying, landed]);
  if (!mounted || still) return null;
  return createPortal(<>{[...flying].map((id, i) => known[id] && <Flight key={id} id={id} shape={known[id].shape} root={known[id].root_id} delay={i * 140} />)}</>, document.body);
}
