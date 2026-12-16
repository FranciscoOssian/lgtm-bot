"use client";
import { AnimatePresence, motion } from "motion/react";
import Spinner from "@/components/ui/Spinner";
import Icon from "@/components/Icons";
import Wave from "@/components/ui/Wave";
import type { Voice } from "@/lib/voice/useVoice";

/** The mic button: tap to start, tap again to finish. Pulses amber while the agent is listening. */
export function MicButton({ v }: { v: Voice }) {
  return (
    <button type="button" className={"iconbtn" + (v.active ? " rec" : "")} title={v.active ? "Finish dictation" : "Dictate"} aria-label={v.active ? "Finish dictation" : "Dictate"} aria-pressed={v.active} onClick={v.toggle}>
      {v.phase === "loading" ? <Spinner /> : <Icon n={v.active ? "check" : "mic"} />}
    </button>
  );
}

/** What is being heard right now. Settled phrases are already in the text box; the strip shows the phrase still forming, with live level bars. Cancel restores the text. */
export function VoiceStrip({ v }: { v: Voice }) {
  return (
    <AnimatePresence initial={false}>
      {(v.active || v.error) && (
        <motion.div key="strip" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }} style={{ overflow: "hidden" }}>
          <div className={"xlive" + (v.partial ? "" : " warm")} role="status" aria-live="polite">
            {v.error ? <><Icon n="alert" size={18} /><p style={{ color: "var(--err)" }}>{v.error}</p><button className="iconbtn" aria-label="Dismiss" onClick={v.dismissError}><Icon n="x" size={16} /></button></>
              : <>{v.phase === "loading" ? <Icon n="spin" spin size={18} /> : <Wave level={v.level} />}<p>{v.phase === "loading" ? "" : v.partial}</p>
                <button className="iconbtn" aria-label="Cancel dictation" title="Cancel" onClick={v.cancel}><Icon n="x" size={16} /></button></>}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
