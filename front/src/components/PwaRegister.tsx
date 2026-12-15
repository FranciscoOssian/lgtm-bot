"use client";
import { useEffect } from "react";

/** Registers the minimal service worker (installability + offline page). Needs HTTPS or localhost. */
export default function PwaRegister() {
  useEffect(() => { if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {}); }, []);
  return null;
}
