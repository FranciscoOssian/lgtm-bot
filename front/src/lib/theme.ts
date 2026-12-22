"use client";
import { useCallback, useEffect, useState } from "react";

export type ThemePref = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

const KEY = "theme";
const EVENT = "theme-changed";

/** The saved preference. Missing/invalid = system (the historical default when nothing was stored). */
export function getThemePref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    if (v === "light" || v === "dark" || v === "system") return v;
  } catch { /* private mode */ }
  return "system";
}

export function resolveTheme(pref: ThemePref): ResolvedTheme {
  if (pref === "light" || pref === "dark") return pref;
  try { return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"; } catch { return "light"; }
}

export function applyTheme(pref: ThemePref): ResolvedTheme {
  const resolved = resolveTheme(pref);
  if (typeof document !== "undefined") document.documentElement.dataset.theme = resolved;
  return resolved;
}

export function setThemePref(pref: ThemePref): void {
  try { localStorage.setItem(KEY, pref); } catch { /* private mode */ }
  applyTheme(pref);
  window.dispatchEvent(new Event(EVENT));
}

/** Current preference + resolved theme. Applies the theme, reacts to the OS preference while `system` is selected,
 *  and keeps every mounted consumer in sync (sidebar, Settings, other tabs). */
export function useTheme(): { pref: ThemePref; resolved: ResolvedTheme; setPref: (p: ThemePref) => void } {
  const [pref, setPrefState] = useState<ThemePref>("system");
  const [resolved, setResolved] = useState<ResolvedTheme>("light");

  useEffect(() => {
    const sync = () => {
      const p = getThemePref();
      setPrefState(p);
      setResolved(applyTheme(p));
    };
    sync();
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const onMedia = () => { if (getThemePref() === "system") setResolved(applyTheme("system")); };
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", sync);
    mq.addEventListener?.("change", onMedia);
    return () => {
      window.removeEventListener(EVENT, sync);
      window.removeEventListener("storage", sync);
      mq.removeEventListener?.("change", onMedia);
    };
  }, []);

  const setPref = useCallback((p: ThemePref) => {
    setPrefState(p);
    setResolved(applyTheme(p));
    setThemePref(p);
  }, []);
  return { pref, resolved, setPref };
}
