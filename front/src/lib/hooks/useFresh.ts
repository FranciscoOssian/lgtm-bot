"use client";
import { useEffect, useRef, useState } from "react";
/** Ids that appeared since the last render of the list (not on first load): lets a new row glow once. */
export function useFresh(ids: string[] | undefined) {
  const seen = useRef<Set<string> | null>(null), [fresh, setFresh] = useState<Set<string>>(new Set());
  const key = (ids ?? []).join(",");
  useEffect(() => {
    if (!ids) return;
    if (!seen.current) { seen.current = new Set(ids); return; }
    const n = ids.filter((i) => !seen.current!.has(i)); ids.forEach((i) => seen.current!.add(i));
    if (n.length) { setFresh(new Set(n)); const t = setTimeout(() => setFresh(new Set()), 1700); return () => clearTimeout(t); }
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return fresh;
}
