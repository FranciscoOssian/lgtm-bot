"use client";
import { useEffect, useMemo, useRef } from "react";
import type { Phase } from "@/lib/call/useCall";

function flower(N = 180) {
  const p: string[] = [];
  for (let i = 0; i < N; i++) { const t = (i / N) * Math.PI * 2, r = 1 + 0.13 * Math.cos(5 * t); p.push(`${i ? "L" : "M"}${(35 * r * Math.cos(t)).toFixed(2)} ${(35 * r * Math.sin(t)).toFixed(2)}`); }
  return p.join("") + "Z";
}

/**
 * The agent on a call. Driven every frame by real loudness (no re-renders): the mouth opens with its own voice,
 * the body leans in and the ring swells with YOUR voice, eyes dart while thinking, it hops when it needs you,
 * and it waves goodbye. Movement says whose turn it is, so no label is needed.
 */
export default function CallFace({ levels, size = 260, win, className = "xcallface" }: { levels: { mic: () => number; voice: () => number; phase: () => Phase }; size?: number; win?: Window; className?: string }) {
  const d = useMemo(() => flower(), []);
  const body = useRef<SVGGElement>(null), eyes = useRef<SVGGElement>(null), mouth = useRef<SVGEllipseElement>(null), smile = useRef<SVGPathElement>(null);
  const ring = useRef<SVGCircleElement>(null), ring2 = useRef<SVGCircleElement>(null), lids = useRef<SVGGElement>(null), dots = useRef<SVGGElement>(null);
  useEffect(() => {
    const W = win ?? window;   // in a Picture-in-Picture window the main page's animation frames stop when its tab is hidden
    let raf = 0, mic = 0, voice = 0, blinkAt = performance.now() + 2500;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const tick = (now: number) => {
      const t = now / 1000, ph = levels.phase();
      mic += (levels.mic() - mic) * 0.25; voice += (levels.voice() - voice) * 0.45;
      const k = still ? 0.2 : 1;
      let tx = 0, ty = Math.sin(t * 1.6) * 2 * k, rot = 0, sc = 1, look = Math.sin(t * 0.7) * 2 * k, open = 0, eyeY = 1;
      if (ph === "listening" || ph === "hearing") { sc = 1 + mic * 0.08; ty -= mic * 6; rot = Math.sin(t * 2) * 1.5 * k; look = 0; }
      if (ph === "thinking" || ph === "connecting") { rot = Math.sin(t * 5) * 4 * k; look = Math.sin(t * 6.5) * 5 * k; }
      if (ph === "speaking") { open = Math.min(1, voice * 1.6); sc = 1 + voice * 0.05; ty -= voice * 5; rot = Math.sin(t * 3.1) * 2 * k; }
      if (ph === "approval") { ty -= Math.abs(Math.sin(t * 4)) * 9 * k; eyeY = 1.25; look = 0; }
      if (ph === "ending" || ph === "ended") { rot = Math.sin(t * 9) * 10 * k; sc = 0.96; }
      if (now > blinkAt) { blinkAt = now + 2200 + Math.random() * 2600; }
      const bl = Math.max(0, 1 - Math.abs(now - (blinkAt - 2200 - 60)) / 60);
      body.current?.setAttribute("transform", `translate(${tx.toFixed(2)} ${ty.toFixed(2)}) rotate(${rot.toFixed(2)}) scale(${sc.toFixed(3)})`);
      eyes.current?.setAttribute("transform", `translate(${look.toFixed(2)} 0)`);
      lids.current?.setAttribute("transform", `translate(0 -3) scale(1 ${(eyeY * (1 - bl * 0.92)).toFixed(3)}) translate(0 3)`);
      // mouth: a smile when quiet, an opening "o" that follows the voice when speaking
      if (mouth.current && smile.current) {
        mouth.current.setAttribute("ry", (0.4 + open * 7).toFixed(2)); mouth.current.setAttribute("rx", (3.4 + open * 2.2).toFixed(2));
        mouth.current.style.opacity = ph === "speaking" || ph === "approval" ? "1" : "0"; smile.current.style.opacity = ph === "speaking" || ph === "approval" ? "0" : "1";
        if (ph === "approval") { mouth.current.setAttribute("ry", "3.6"); mouth.current.setAttribute("rx", "3"); }
      }
      const listen = ph === "listening" || ph === "hearing";
      ring.current?.setAttribute("r", (44 + (listen ? mic * 16 : ph === "speaking" ? voice * 8 : 0)).toFixed(2));
      if (ring.current) ring.current.style.opacity = listen ? String(0.25 + mic * 0.6) : ph === "speaking" ? String(0.15 + voice * 0.4) : ph === "approval" ? "0.7" : "0.12";
      ring2.current?.setAttribute("r", (48 + ((t * 18) % 18)).toFixed(2));
      if (ring2.current) ring2.current.style.opacity = ph === "approval" ? String(0.6 * (1 - ((t * 18) % 18) / 18)) : "0";
      if (dots.current) { dots.current.style.opacity = ph === "thinking" || ph === "connecting" ? "1" : "0"; dots.current.setAttribute("transform", `rotate(${(t * 140) % 360})`); }
      raf = W.requestAnimationFrame(tick);
    };
    raf = W.requestAnimationFrame(tick);
    return () => W.cancelAnimationFrame(raf);
  }, [levels, win]);
  return (
    <svg viewBox="-70 -70 140 140" width={size} height={size} className={className} aria-hidden style={{ overflow: "visible" }}>
      <defs><radialGradient id={"cf" + className} cx="35%" cy="28%" r="85%"><stop offset="0" stopColor="color-mix(in srgb, var(--accent) 65%, white)" /><stop offset="1" stopColor="var(--accent)" /></radialGradient></defs>
      <circle ref={ring} r="44" fill="none" stroke="var(--accent)" strokeWidth="2.5" />
      <circle ref={ring2} r="48" fill="none" stroke="var(--accent)" strokeWidth="2" />
      <g ref={dots}>{[0, 1, 2].map((i) => <circle key={i} cx={Math.cos((i * 2 * Math.PI) / 3) * 56} cy={Math.sin((i * 2 * Math.PI) / 3) * 56} r="3" fill="var(--accent)" />)}</g>
      <g ref={body}>
        <path d={d} fill={`url(#cf${className})`} />
        <g ref={eyes}>
          <g ref={lids}>{[-12, 12].map((x) => <g key={x}><ellipse cx={x} cy={-3} rx={4.4} ry={6.8} fill="#1a1a18" /><circle cx={x + 1.5} cy={-5.6} r={1.5} fill="#fff" /></g>)}</g>
          <path ref={smile} d="M-7 11 Q0 17 7 11" fill="none" stroke="#1a1a18" strokeWidth="2.6" strokeLinecap="round" />
          <ellipse ref={mouth} cx={0} cy={13} rx={3.4} ry={0.4} fill="#1a1a18" style={{ opacity: 0 }} />
        </g>
      </g>
    </svg>
  );
}
