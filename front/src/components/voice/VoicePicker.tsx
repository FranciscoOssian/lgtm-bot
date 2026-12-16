"use client";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icons";
import Choice, { type ChoiceOpt } from "@/components/ui/Choice";
import Chips from "@/components/ui/Chips";
import Wave from "@/components/ui/Wave";
import { api } from "@/lib/api";
import { deviceLang, getVoice, LANGS, setVoice, speechCtor, WHISPER_MODELS, type Engine, type VoiceCfg } from "@/lib/voice/config";
import { startVoice, type Session } from "@/lib/voice/engines";
import { msgOf, useGet } from "@/lib/ui";

/** Choose how this device turns speech into text, set it up, try it, save it. Used in Settings and in the first-use sheet. */
export default function VoicePicker({ onSaved, saveLabel = "Save" }: { onSaved?: (c: VoiceCfg) => void; saveLabel?: string }) {
  const status = useGet("/api/stt/status");
  const cur = useRef<VoiceCfg | null>(null);
  const [engine, setEngine] = useState<Engine | null>(null);
  const [lang, setLang] = useState("en-US");
  const [model, setModel] = useState("base");
  const [key, setKey] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [test, setTest] = useState<{ on: boolean; heard: string; loading: boolean }>({ on: false, heard: "", loading: false });
  const level = useRef(0), sess = useRef<Session | null>(null), finals = useRef("");
  const [browserOk, setBrowserOk] = useState(true), [secure, setSecure] = useState(true);

  useEffect(() => {
    const v = getVoice(); cur.current = v;
    setEngine(v?.engine ?? null); setLang(v?.lang ?? deviceLang()); setModel(v?.model ?? "base");
    setBrowserOk(!!speechCtor()); setSecure(window.isSecureContext);
    const t = setInterval(() => { level.current *= 0.82; }, 60);
    return () => { clearInterval(t); sess.current?.stop(); };
  }, []);

  const st = status.data;
  const opts: ChoiceOpt<Engine>[] = [
    { value: "browser", icon: "globe", title: "This browser", note: "Nothing to set up. The browser decides where audio is processed.", disabled: !browserOk, tags: browserOk ? [{ text: "No setup", tone: "ok" }] : [{ text: "Not supported here", tone: "err" }] },
    { value: "whisper", icon: "laptop", title: "Whisper on your computer", note: "Runs in the app's server. Audio stays on your machine.", disabled: st ? !st.whisper.ready : false, tags: st && !st.whisper.ready ? [{ text: "Not installed", tone: "err" }] : [{ text: "Private", tone: "ok" }, { text: "Downloads a model once" }] },
    { value: "deepgram", icon: "cloud", title: "Deepgram", note: "Fast, streams while you talk. Needs your API key.", tags: st && !st.deepgram.ready ? [{ text: "Cloud", tone: "amber" }, { text: "Needs a key" }] : [{ text: "Cloud", tone: "amber" }, { text: "Key saved", tone: "ok" }] },
  ];

  const stopTest = () => { sess.current?.stop(); sess.current = null; setTest((t) => ({ ...t, on: false, loading: false })); };
  const runTest = async () => {
    if (test.on) { stopTest(); return; }
    if (!engine) return;
    setErr(null); finals.current = ""; setTest({ on: true, heard: "", loading: true });
    try {
      await save(false);
      sess.current = await startVoice({ engine, lang, model: engine === "whisper" ? model : undefined }, {
        level: (n) => { level.current = Math.max(level.current, n); }, partial: (t) => setTest((x) => ({ ...x, heard: (finals.current + " " + t).trim() })),
        final: (t) => { finals.current = (finals.current + " " + t).trim(); setTest((x) => ({ ...x, heard: finals.current })); },
        status: (s) => setTest((x) => ({ ...x, loading: s === "loading" })), error: (m) => { setErr(m); stopTest(); }, end: () => setTest((x) => ({ ...x, on: false, loading: false })),
      });
    } catch (e) { setErr(msgOf(e)); setTest({ on: false, heard: "", loading: false }); }
  };

  const save = async (done = true) => {
    if (!engine) return;
    setBusy(true); setErr(null);
    try {
      if (engine === "deepgram" && key.trim()) { await api.put("/api/config/stt", { json: { provider: "deepgram", language: lang, model: "nova-3", api_key: key.trim() } }); setKey(""); status.reload(); }
      const cfg: VoiceCfg = { engine, lang, ...(engine === "whisper" ? { model } : {}) };
      if (engine === "deepgram" && !key.trim() && st && !st.deepgram.ready) throw new Error("Paste your Deepgram API key first");
      setVoice(cfg); cur.current = cfg;
      if (done) onSaved?.(cfg);
    } catch (e) { setErr(msgOf(e)); throw e; } finally { setBusy(false); }
  };

  return (
    <div className="stack" style={{ gap: 18 }}>
      {!secure && <div className="xnote"><Icon n="alert" size={16} /><span>The microphone only works on HTTPS or localhost. Open the app through your HTTPS address on this device.</span></div>}
      <Choice label="Speech engine" value={engine} onChange={(v) => { stopTest(); setEngine(v); }} options={opts} cols={3} />
      {engine === "deepgram" && (
        <label className="xfield"><span>Deepgram API key</span>
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={st?.deepgram.ready ? "Saved. Paste a new one to replace it" : "Paste key"} />
          <small>Stored encrypted on the server. Audio goes browser to this app to Deepgram.</small></label>
      )}
      {engine === "whisper" && (
        <div className="xfield"><span>Model</span>
          <Chips label="Whisper model" value={model} onChange={setModel} options={WHISPER_MODELS.map(([v, l]) => ({ value: v, label: l }))} />
          <small>{WHISPER_MODELS.find(([v]) => v === model)?.[2]}. The first time you dictate, the model downloads (needs internet once).</small></div>
      )}
      {engine && (
        <div className="xfield"><span>Language</span><Chips label="Language" value={lang} onChange={setLang} options={LANGS.map(([v, l]) => ({ value: v, label: l }))} /></div>
      )}
      {engine && (
        <div className="xgroup"><div className="xtry">
          <button className={"iconbtn" + (test.on ? " rec" : "")} onClick={runTest} aria-label={test.on ? "Stop test" : "Try it"} aria-pressed={test.on}><Icon n={test.loading ? "spin" : test.on ? "stop" : "mic"} spin={test.loading} /></button>
          {test.on && !test.loading && <Wave level={level} />}
          <p aria-live="polite">{test.on ? (test.loading ? "Getting ready…" : test.heard || "Say something") : test.heard || "Try it"}</p>
        </div></div>
      )}
      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" disabled={!engine || busy} onClick={() => save().catch(() => {})}>{saveLabel}</button>
    </div>
  );
}
