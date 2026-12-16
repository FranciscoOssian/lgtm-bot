"use client";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import Icon from "@/components/Icons";
import { cn } from "@/lib/cn";
import Spinner, { DrawCheck } from "./Spinner";

/** Square icon tile. Shows a lucide icon, or the publisher's https icon (monogram if it fails). When the icon changes
 *  (idle → working → done) the old one turns away and the new one turns in, so state changes read as one continuous motion. */
export default function Tile({ icon, src, label, tone, size = 40, className }: { icon?: string; src?: string | null; label?: string; tone?: "ink" | "amber" | "ok" | "err"; size?: number; className?: string }) {
  const [bad, setBad] = useState(false);
  const mono = (label ?? "?").trim().charAt(0).toUpperCase();
  const s = Math.round(size * 0.5);
  const key = src && !bad ? "img" : icon ?? "mono";
  return (
    <span className={cn("xtile", tone, className)} style={{ width: size, height: size, transition: "background-color .25s, color .25s" }} aria-hidden>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span key={key} style={{ display: "grid", placeItems: "center" }} initial={{ scale: 0.4, opacity: 0, rotate: -40 }} animate={{ scale: 1, opacity: 1, rotate: 0 }} exit={{ scale: 0.4, opacity: 0, rotate: 40 }} transition={{ type: "spring", stiffness: 500, damping: 30 }}>
          {src && !bad ? /* eslint-disable-next-line @next/next/no-img-element */ <img src={src} alt="" width={size - 14} height={size - 14} referrerPolicy="no-referrer" loading="lazy" onError={() => setBad(true)} />
            : icon === "spin" ? <Spinner size={s} /> : icon === "check" ? <DrawCheck size={s} /> : icon ? <Icon n={icon} size={s} /> : <b>{mono}</b>}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}
