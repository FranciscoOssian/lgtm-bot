import { api } from "@/lib/api";
import { speechCtor, type VoiceCfg } from "./config";

export type Handlers = {
  level: (n: number) => void;                 // 0..1 microphone level (or activity, for engines that do not expose audio)
  partial: (t: string) => void;               // what is being heard right now; replaced on every call
  final: (t: string) => void;                 // a settled piece; never revised
  status: (s: "loading" | "listening") => void;
  error: (m: string) => void;
  end: () => void;                            // the session is over (by stop, error or the engine itself)
};
export type Session = { stop: () => void };

const WORKLET = `class P extends AudioWorkletProcessor{process(i){const c=i[0][0];if(c)this.port.postMessage(c.slice(0));return true}}registerProcessor('pcm',P)`;

/** Streams mic audio (16 kHz PCM16) to our backend over a WebSocket (single-use ticket from the BFF). Deepgram or local Whisper decide what comes back. */
async function viaServer(cfg: VoiceCfg, h: Handlers): Promise<Session> {
  const { ticket } = await api.post("/api/stt/ticket");
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  let closed = false, ready = cfg.engine === "deepgram";   // whisper tells us when its model is loaded; until then we do not send audio
  const ctx = new AudioContext({ sampleRate: 16000 });
  const cleanup = () => { if (closed) return; closed = true; stream.getTracks().forEach((t) => t.stop()); ctx.close().catch(() => {}); h.end(); };
  try {
    await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" })));
    const q = new URLSearchParams({ ticket, provider: cfg.engine, lang: cfg.lang, ...(cfg.model ? { model: cfg.model } : {}) });
    const base = process.env.NEXT_PUBLIC_BACKEND_WS_URL ?? `${location.protocol === "https:" ? "wss" : "ws"}://${location.hostname}:8000`;
    const ws = new WebSocket(`${base}/ws/stt?${q}`);
    ws.binaryType = "arraybuffer";
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "error") { h.error(m.message); try { ws.close(); } catch {} }
      else if (m.type === "status") { if (m.state === "ready") { ready = true; h.status("listening"); } else h.status("loading"); }
      else if (m.type === "final") { h.partial(""); h.final(m.text); }
      else if (m.type === "partial") h.partial(m.text);
    };
    ws.onclose = () => cleanup();
    await new Promise<void>((res, rej) => { ws.onopen = () => res(); ws.onerror = () => rej(new Error("Could not reach the voice service")); });
    if (cfg.engine === "deepgram") h.status("listening"); else h.status("loading");
    const node = new AudioWorkletNode(ctx, "pcm");
    node.port.onmessage = (e) => {
      const f: Float32Array = e.data; let sum = 0;
      const out = new Int16Array(f.length);
      for (let i = 0; i < f.length; i++) { const s = Math.max(-1, Math.min(1, f[i])); sum += s * s; out[i] = s < 0 ? s * 0x8000 : s * 0x7fff; }
      h.level(Math.min(1, Math.sqrt(sum / f.length) * 7));
      if (ready && ws.readyState === 1) ws.send(out.buffer);
    };
    ctx.createMediaStreamSource(stream).connect(node);
    return { stop: () => { try { ws.readyState === 1 && ws.send(JSON.stringify({ type: "stop" })); } catch {} setTimeout(() => { try { ws.close(); } catch {} }, 4000); stream.getTracks().forEach((t) => t.stop()); } };
  } catch (e) { cleanup(); throw e; }
}

/** The browser's own recognizer (Web Speech). Where the audio is processed is the browser vendor's decision, not ours. No raw audio is exposed, so `level` just pulses when words arrive. */
async function viaBrowser(cfg: VoiceCfg, h: Handlers): Promise<Session> {
  const SR = speechCtor();
  if (!SR) throw new Error("This browser has no built-in speech recognition");
  const rec = new SR();
  rec.lang = cfg.lang; rec.continuous = true; rec.interimResults = true;
  let stopping = false, started = false;
  rec.onstart = () => { if (!started) { started = true; h.status("listening"); } };
  rec.onresult = (e: any) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) h.final(String(r[0].transcript).trim()); else interim += r[0].transcript;
    }
    h.partial(interim.trim()); h.level(0.8);
  };
  rec.onerror = (e: any) => { if (e.error === "no-speech" || e.error === "aborted") return; stopping = true; h.error(e.error === "not-allowed" ? "Microphone permission was denied" : `Speech recognition failed (${e.error})`); };
  rec.onend = () => { if (!stopping) { try { rec.start(); return; } catch { /* fall through */ } } h.end(); };   // Chrome ends sessions after silence: keep going until the user stops
  rec.start();
  return { stop: () => { stopping = true; try { rec.stop(); } catch {} } };
}

export const startVoice = (cfg: VoiceCfg, h: Handlers): Promise<Session> => (cfg.engine === "browser" ? viaBrowser(cfg, h) : viaServer(cfg, h));
