"use client";
import { useEffect, type RefObject } from "react";

/**
 * Marks a scroll container with data-more-start / data-more-end when content is hidden on that side, so CSS can fade
 * the edge (shape says "there is more here"). Horizontal mode also turns a vertical mouse wheel into horizontal
 * scrolling, so a row of chips can be scrolled without a trackpad.
 */
export function useScrollEdges(ref: RefObject<HTMLElement | null>, axis: "x" | "y" = "y") {
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const upd = () => {
      const pos = axis === "x" ? el.scrollLeft : el.scrollTop, max = axis === "x" ? el.scrollWidth - el.clientWidth : el.scrollHeight - el.clientHeight;
      el.toggleAttribute("data-more-start", pos > 2); el.toggleAttribute("data-more-end", pos < max - 2);
    };
    const wheel = (e: WheelEvent) => {
      if (axis !== "x" || Math.abs(e.deltaY) <= Math.abs(e.deltaX) || el.scrollWidth <= el.clientWidth) return;
      const max = el.scrollWidth - el.clientWidth;
      if ((e.deltaY < 0 && el.scrollLeft <= 0) || (e.deltaY > 0 && el.scrollLeft >= max)) return; // let the page scroll at the ends
      e.preventDefault(); el.scrollLeft += e.deltaY;
    };
    upd();
    const ro = new ResizeObserver(upd); ro.observe(el); for (const c of Array.from(el.children)) ro.observe(c);
    const mo = new MutationObserver(upd); mo.observe(el, { childList: true, subtree: true, attributes: true, attributeFilter: ["open"] });
    el.addEventListener("scroll", upd, { passive: true }); el.addEventListener("wheel", wheel, { passive: false });
    return () => { ro.disconnect(); mo.disconnect(); el.removeEventListener("scroll", upd); el.removeEventListener("wheel", wheel); };
  }, [ref, axis]);
}
