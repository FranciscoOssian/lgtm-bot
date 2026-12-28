"use client";
import { Dialog } from "radix-ui";
import { AnimatePresence, motion, useDragControls } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { useScrollEdges } from "@/lib/hooks/useScrollEdges";
import Icon from "@/components/Icons";

export function useMobile() {
  const [m, setM] = useState(false);
  useEffect(() => { const q = matchMedia("(max-width:800px)"); const f = () => setM(q.matches); f(); q.addEventListener("change", f); return () => q.removeEventListener("change", f); }, []);
  return m;
}

/** Modal surface. Desktop: centered card that scales in. Mobile (≤800px): bottom sheet, draggable by its handle. Radix Dialog gives focus trap, Esc and outside-press. */
/** Scrolling body: fades the edge where content is hidden, and when a disclosure opens it scrolls it into view
 *  (so opening "Limits" at the bottom never leaves the new fields below the fold). */
function Body({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useScrollEdges(ref, "y");
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const onToggle = (e: Event) => { const d = e.target as HTMLDetailsElement; if (d.tagName === "DETAILS" && d.open) setTimeout(() => {
      // put the opened section in view: whole of it if it fits, otherwise its top
      const y = d.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - 8, h = d.offsetHeight + 16, room = el.clientHeight;
      el.scrollTo({ top: h > room ? y : Math.max(el.scrollTop, y + h - room), behavior: "smooth" });
    }, 30); };
    el.addEventListener("toggle", onToggle, true);
    return () => el.removeEventListener("toggle", onToggle, true);
  }, []);
  return <div ref={ref} className="sx-body">{children}</div>;
}

export default function Sheet({ open, onOpenChange, title, children, wide }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; children: React.ReactNode; wide?: boolean }) {
  const mobile = useMobile();
  const drag = useDragControls();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount><motion.div className="sx-overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }} /></Dialog.Overlay>
            <div className="sx-wrap">
              <Dialog.Content asChild forceMount aria-describedby={undefined}>
                {mobile ? (
                  <motion.div className={"sx-panel" + (wide ? " wide" : "")} initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={{ type: "spring", stiffness: 380, damping: 38 }}
                    drag="y" dragControls={drag} dragListener={false} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0, bottom: 0.6 }}
                    onDragEnd={(_, i) => { if (i.offset.y > 90 || i.velocity.y > 500) onOpenChange(false); }}>
                    <div className="sheethead" onPointerDown={(e) => drag.start(e)}><i /></div>
                    <Dialog.Title className="sx-vh">{title}</Dialog.Title>
                    <Body>{children}</Body>
                  </motion.div>
                ) : (
                  <motion.div className={"sx-panel" + (wide ? " wide" : "")} initial={{ opacity: 0, scale: 0.97, y: 10 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98, y: 6 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}>
                    <Dialog.Title className="sx-vh">{title}</Dialog.Title>
                    <Dialog.Close className="iconbtn sx-close" aria-label="Close"><Icon n="x" /></Dialog.Close>
                    <Body>{children}</Body>
                  </motion.div>
                )}
              </Dialog.Content>
            </div>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}
