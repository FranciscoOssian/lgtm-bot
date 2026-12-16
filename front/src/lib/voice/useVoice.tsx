"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import VoiceSheet from "@/components/voice/VoiceSheet";
import { getVoice } from "./config";
import { startVoice, type Session } from "./engines";

export type Phase = "idle" | "loading" | "listening";
const join = (a: string, b: string) => (a && b ? a.replace(/\s*$/, " ") + b : a + b);

/** Dictation into any text box. Settled phrases land in the box as they settle; what is still being heard shows in a strip above it (`partial`).
 *  First use (no engine chosen on this device) opens the setup sheet, then starts. `cancel` puts the text back as it was. */
export function useVoice(getValue: () => string, setValue: (t: string) => void) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [partial, setPartial] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [setup, setSetup] = useState(false);
  const level = useRef(0);
  const s = useRef<{ sess: Session | null; base: string; finals: string; token: number }>({ sess: null, base: "", finals: "", token: 0 });

  useEffect(() => { const t = setInterval(() => { level.current *= 0.82; }, 60); return () => clearInterval(t); }, []);

  const finish = useCallback(() => { s.current.sess = null; setPhase("idle"); setPartial(""); level.current = 0; }, []);
  // stop keeps the token on purpose: the engine still flushes the last phrase after we ask it to stop, and that phrase must land in the box.
  const stop = useCallback(() => { s.current.sess?.stop(); setPhase("idle"); setPartial(""); level.current = 0; }, []);
  const release = useCallback(() => { s.current.token++; s.current.sess?.stop(); finish(); }, [finish]);   // end the session and ignore anything still in flight (used when the message is sent)
  const cancel = useCallback(() => { s.current.token++; s.current.sess?.stop(); setValue(s.current.base); finish(); }, [setValue, finish]);

  const begin = useCallback(async () => {
    const cfg = getVoice();
    if (!cfg) { setSetup(true); return; }
    setError(null);
    const token = ++s.current.token;
    Object.assign(s.current, { base: getValue(), finals: "" });
    setPhase("loading");
    try {
      const sess = await startVoice(cfg, {
        level: (n) => { level.current = Math.max(level.current, n); },
        partial: (t) => token === s.current.token && setPartial(t),
        final: (t) => { if (token !== s.current.token || !t) return; s.current.finals = join(s.current.finals, t); setValue(join(s.current.base, s.current.finals)); },
        status: (x) => token === s.current.token && setPhase(x),
        error: (m) => { if (token === s.current.token) { setError(m); finish(); } },
        end: () => { if (token === s.current.token) finish(); },
      });
      if (token !== s.current.token) { sess.stop(); return; }
      s.current.sess = sess;
    } catch (e) { setError(e instanceof Error ? e.message : "Microphone unavailable"); finish(); }
  }, [getValue, setValue, finish]);

  useEffect(() => () => { s.current.token++; s.current.sess?.stop(); }, []);

  const toggle = useCallback(() => (phase === "idle" ? begin() : stop()), [phase, begin, stop]);
  const sheet = <VoiceSheet open={setup} onOpenChange={setSetup} onDone={() => { setSetup(false); setTimeout(begin, 120); }} />;
  return { phase, partial, error, level, toggle, cancel, release, sheet, active: phase !== "idle", dismissError: () => setError(null) };
}
export type Voice = ReturnType<typeof useVoice>;
