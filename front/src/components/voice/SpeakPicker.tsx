"use client";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icons";
import Choice, { type ChoiceOpt } from "@/components/ui/Choice";
import Chips from "@/components/ui/Chips";
import Wave from "@/components/ui/Wave";
import { api } from "@/lib/api";
import { deviceLang, getVoice } from "@/lib/voice/config";
import { createSpeaker, getSpeak, setSpeak, type SpeakEngine, type Speaker } from "@/lib/voice/speak";
import { msgOf, useGet } from "@/lib/ui";

const SAMPLE: Record<string, string> = { pt: "Oi! Encontrei três vagas novas. Quer que eu leia?", en: "Hi! I found three new roles. Want me to read them?" };

/** How the agent talks on calls, on this device: the browser's voice, a local voice on the server, or a cloud voice with your key. */
export default function SpeakPicker() {
  const status = useGet("/api/tts/status", undefined, 10000), cfg = useGet("/api/config/tts");
  const [engine, setEngine] = useState<SpeakEngine>("browser"), [voice, setVoice] = useState<string | undefined>();
  const [voices, setVoices] = useState<string[]>([]), [key, setKey] = useState(""), [base, setBase] = useState("");
  const [err, setErr] = useState<string | null>(null), [saved, setSaved] = useState(false), [playing, setPlaying] = useState(false);
  const spk = useRef<Speaker | null>(null), level = useRef(0), lang = useRef("en-US");
  useEffect(() => { const s = getSpeak(); if (s) { setEngine(s.engine); setVoice(s.voice); } lang.current = getVoice()?.lang ?? deviceLang(); return () => spk.current?.close(); }, []);
  useEffect(() => {
    setVoices([]);
    if (engine === "browser") { const l = lang.current.slice(0, 2); const f = () => setVoices(speechSynthesis.getVoices().filter((v) => v.lang.startsWith(l)).map((v) => v.name).slice(0, 12)); f(); speechSynthesis.onvoiceschanged = f; return; }
    api.get("/api/tts/voices", { query: { provider: engine } }).then((r) => setVoices(r.voices)).catch(() => {});
  }, [engine]);
  useEffect(() => { setBase(cfg.data?.openai_base ?? ""); }, [cfg.data]);
  const st = status.data, hints = cfg.data?.key_hints ?? {};
  const tag = (ok: boolean | undefined, d?: string) => ok ? [{ text: "Ready", tone: "ok" as const }] : d ? [{ text: d.length > 28 ? d.slice(0, 28) + "…" : d }] : [];
  const opts: ChoiceOpt<SpeakEngine>[] = [
    { value: "browser", icon: "globe", title: "This browser", note: "Instant, nothing to set up. Sounds robotic on some systems.", tags: [{ text: "No setup", tone: "ok" }] },
    { value: "kokoro", icon: "laptop", title: "Local voice", note: "Kokoro runs in the app's server. Natural, free, private.", tags: tag(st?.kokoro.ready, st?.kokoro.detail) },
    { value: "openai", icon: "cloud", title: "OpenAI", note: "Or any OpenAI-compatible speech API.", tags: tag(st?.openai.ready, "Needs a key") },
    { value: "elevenlabs", icon: "cloud", title: "ElevenLabs", note: "Very natural voices.", tags: tag(st?.elevenlabs.ready, "Needs a key") },
    { value: "deepgram", icon: "cloud", title: "Deepgram Aura", note: "Fast. Uses your dictation key if you set one.", tags: tag(st?.deepgram.ready, "Needs a key") },
  ];
  const cloud = engine === "openai" || engine === "elevenlabs" || engine === "deepgram";
  const saveKey = async () => {
    setErr(null);
    try { await api.put("/api/config/tts", { json: { provider: engine as "openai", api_key: key || undefined, openai_base: engine === "openai" ? base : undefined } }); setKey(""); cfg.reload(); status.reload(); }
    catch (e) { setErr(msgOf(e)); }
  };
  const tryIt = () => {
    spk.current?.close(); setErr(null);
    const s = createSpeaker({ engine, voice }, lang.current); spk.current = s;
    s.onSentence((x) => setPlaying(!!x)); s.onIdle(() => setPlaying(false));
    const meter = () => { level.current = s.level(); if (spk.current === s) requestAnimationFrame(meter); }; meter();
    s.say(SAMPLE[lang.current.slice(0, 2)] ?? SAMPLE.en);
  };
  const save = () => { setSpeak({ engine, voice }); setSaved(true); setTimeout(() => setSaved(false), 1600); };
  return (
    <div className="xform">
      <Choice label="How the agent speaks" value={engine} onChange={(v) => { setEngine(v); setVoice(undefined); }} options={opts} />
      {engine === "kokoro" && st && !st.kokoro.ready && !/install/.test(st.kokoro.detail ?? "") && (
        <button className="btn" onClick={() => api.post("/api/tts/kokoro/download").then(() => status.reload())} disabled={/downloading|loading/.test(st.kokoro.detail ?? "")}>
          <Icon n={/downloading|loading/.test(st.kokoro.detail ?? "") ? "spin" : "down"} size={16} />{/downloading|loading/.test(st.kokoro.detail ?? "") ? st.kokoro.detail : "Download the voice (~350 MB, once)"}
        </button>)}
      {cloud && (
        <div className="xwhenrow">
          <label className="xtime"><Icon n="key" size={16} /><input type="password" autoComplete="off" aria-label={`${engine} API key`} placeholder={hints[engine] ? `Saved ${hints[engine]}` : "API key"} value={key} onChange={(e) => setKey(e.target.value)} /></label>
          {engine === "openai" && <label className="xtime"><Icon n="server" size={16} /><input aria-label="Base URL" placeholder="https://api.openai.com/v1" value={base} onChange={(e) => setBase(e.target.value)} /></label>}
          <button className="btn" onClick={saveKey} disabled={!key && !(engine === "openai" && base !== (cfg.data?.openai_base ?? ""))}>Save key</button>
        </div>)}
      {voices.length > 0 && <Chips label="Voice" value={voice ?? ""} onChange={(v) => setVoice(v)} options={voices.map((v) => ({ value: v.split(":")[0], label: (v.split(":")[1] || v).replace(/^[a-z]{2}_/, "") }))} />}
      <div className="xtry">
        <button className={"iconbtn" + (playing ? " rec" : "")} onClick={playing ? () => spk.current?.stop() : tryIt} aria-label={playing ? "Stop" : "Try this voice"}><Icon n={playing ? "stop" : "play"} /></button>
        {playing ? <Wave level={level} /> : <span className="xs">Try it</span>}
      </div>
      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" onClick={save}>{saved ? <><Icon n="check" size={16} />Saved</> : "Save"}</button>
    </div>
  );
}
