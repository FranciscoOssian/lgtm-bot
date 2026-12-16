"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Chat from "@/components/Chat";
import Icon from "@/components/Icons";
import Sheet from "@/components/ui/Sheet";
import { MicButton, VoiceStrip } from "@/components/voice/Mic";
import { api } from "@/lib/api";
import { msgOf } from "@/lib/ui";
import { useVoice } from "@/lib/voice/useVoice";

const IDEAS = ["Every weekday at 8, find new remote C# jobs", "Every Friday at 5pm, review my week", "Tomorrow at 9, remind me to call the bank"];

/** Say or type a task. It opens a throw-away chat that can only create/edit tasks; closing it deletes the chat, the task stays. */
export default function TaskComposer({ onChanged }: { onChanged: () => void }) {
  const [text, setText] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ id: string; first: string } | null>(null);
  const ta = useRef<HTMLTextAreaElement>(null), textRef = useRef(text);
  textRef.current = text;
  const voice = useVoice(useCallback(() => textRef.current, []), setText);
  useEffect(() => { const el = ta.current; if (el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 160) + "px"; } }, [text]);

  const start = async (t = text.trim()) => {
    if (!t || busy) return;
    voice.release(); setBusy(true); setErr(null);
    try { const c = await api.post("/api/conversations", { json: { purpose: "task" } }); setDraft({ id: c.id, first: t }); setText(""); }
    catch (e) { setErr(msgOf(e)); }
    setBusy(false);
  };
  const close = () => {
    if (draft) api.delete("/api/conversations/{cid}", { path: { cid: draft.id } }).catch(() => {});
    setDraft(null); onChanged();
  };
  // while the draft chat is open the agent may create/edit tasks: keep the list behind it fresh
  useEffect(() => { if (!draft) return; const t = setInterval(onChanged, 3000); return () => clearInterval(t); }, [draft, onChanged]);

  return (
    <>
      <div className="xcomposer">
        <VoiceStrip v={voice} />
        <textarea ref={ta} rows={1} value={text} aria-label="Describe a task" enterKeyHint="send" placeholder="Every weekday at 8, find new remote C# jobs…" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !matchMedia("(max-width: 800px)").matches) { e.preventDefault(); start(); } }} />
        <div className="xact"><MicButton v={voice} /><button className="send" aria-label="Create task" disabled={!text.trim() || busy} onClick={() => start()}><Icon n={busy ? "spin" : "up"} size={18} /></button></div>
      </div>
      {!text && <div className="xchips wrap" aria-label="Examples">{IDEAS.map((i) => <button key={i} type="button" onClick={() => start(i)}><Icon n="sparkle" size={14} /><span>{i}</span></button>)}</div>}
      {err && <div className="banner" role="alert">{err}</div>}
      {voice.sheet}
      <Sheet open={!!draft} onOpenChange={(o) => !o && close()} title="New task" wide>
        <div className="xsheet-h"><h3><Icon n="calclock" size={18} /> New task</h3><span className="xs">This chat disappears when you close it. The task stays.</span></div>
        {draft && <div className="xdraft"><Chat id={draft.id} draft autoSend={draft.first} /></div>}
      </Sheet>
    </>
  );
}
