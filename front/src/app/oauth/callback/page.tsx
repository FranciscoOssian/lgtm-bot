"use client";
import { motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icons";
import Tile from "@/components/ui/Tile";
import { api } from "@/lib/api";
import { pending, queueResume } from "@/lib/oauth/signin";

/** The service sends the browser here after sign-in. Hand the code to the back-end (through the proxy), then go back to where you were. */
export default function OAuthCallback() {
  const router = useRouter();
  const [st, setSt] = useState<{ phase: "busy" | "ok" | "err"; name: string; text: string; back: string }>({ phase: "busy", name: "", text: "Finishing sign-in…", back: "/connectors" });
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true;
    const q = new URLSearchParams(window.location.search), p = pending();
    const name = p?.name ?? "", back = p?.back ?? "/connectors";
    const state = q.get("state");
    if (!state) { setSt({ phase: "err", name, text: "This page opens after signing in to a service. Nothing to finish here.", back }); return; }
    window.history.replaceState(null, "", "/oauth/callback");   // the code is single-use: don't leave it in the address bar or history
    api.post("/api/oauth/finish", { json: { state, code: q.get("code"), error: q.get("error") } })
      .then((s) => {
        const ok = s.status === "connected";
        setSt({ phase: ok ? "ok" : "err", name: s.name, back, text: ok ? `${s.name} is connected · ${s.tools.length === 1 ? "1 tool" : s.tools.length + " tools"}` : s.last_error ?? "Signed in, but couldn't connect." });
        if (ok && p?.resume) queueResume(back, p.resume);
        if (ok) setTimeout(() => router.replace(back), 1400);
      })
      .catch((e) => setSt({ phase: "err", name, back, text: e instanceof Error ? e.message : String(e) }));
  }, [router]);

  return (
    <div className="oa-wrap">
      <motion.div className="oa-card" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }} aria-live="polite">
        <Tile icon={st.phase === "busy" ? "spin" : st.phase === "ok" ? "check" : "alert"} tone={st.phase === "ok" ? "ok" : st.phase === "err" ? "err" : undefined} size={72} />
        <h1>{st.phase === "busy" ? (st.name ? `Signing in to ${st.name}` : "Signing in") : st.phase === "ok" ? "Connected" : "Sign-in didn't finish"}</h1>
        <p className="muted">{st.text}</p>
        {st.phase === "err" && <Link className="btn" href={st.back}><Icon n="back" size={16} /> Back to the app</Link>}
      </motion.div>
    </div>
  );
}
