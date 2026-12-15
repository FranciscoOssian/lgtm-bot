"use client";
import { useCallback, useRef, useState } from "react";
import { api } from "./api";

const WORKLET = `class P extends AudioWorkletProcessor{process(i){const c=i[0][0];if(c)this.port.postMessage(c.slice(0));return true}}registerProcessor('pcm',P)`;

/** Streams mic audio (16 kHz PCM16) over a WebSocket (single-use ticket from the BFF); partial transcripts arrive while speaking. */
export function useDictation(getText: () => string, setText: (t: string) => void) {
  const [active, setActive] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const ref = useRef<{ ws?: WebSocket; ctx?: AudioContext; stream?: MediaStream } | null>(null);

  const stop = useCallback(() => {
    const r = ref.current; ref.current = null;
    try { r?.ws?.readyState === 1 && r.ws.send(JSON.stringify({ type: "stop" })); } catch {}
    setTimeout(() => { try { r?.ws?.close(); } catch {} }, 600);
    r?.stream?.getTracks().forEach((t) => t.stop());
    r?.ctx?.close().catch(() => {});
    setActive(false);
  }, []);

  const start = useCallback(async () => {
    setErr(null);
    try {
      const { ticket } = await api.post("/api/stt/ticket");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      const ctx = new AudioContext({ sampleRate: 16000 });
      await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" })));
      const ws = new WebSocket(`${process.env.NEXT_PUBLIC_BACKEND_WS_URL ?? `${location.protocol === "https:" ? "wss" : "ws"}://${location.hostname}:8000`}/ws/stt?ticket=${encodeURIComponent(ticket)}`);
      ws.binaryType = "arraybuffer";
      const base = getText() ? getText().replace(/\s*$/, " ") : "";
      let finals = "";
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "error") { setErr(m.message); stop(); return; }
        if (m.type === "final") finals += (finals ? " " : "") + m.text;
        setText(base + finals + (m.type === "partial" ? (finals ? " " : "") + m.text : ""));
      };
      ws.onclose = () => { if (ref.current) stop(); };
      await new Promise<void>((res, rej) => { ws.onopen = () => res(); ws.onerror = () => rej(new Error("voice connection failed")); });
      const src = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "pcm");
      node.port.onmessage = (e) => {
        if (ws.readyState !== 1) return;
        const f: Float32Array = e.data; const out = new Int16Array(f.length);
        for (let i = 0; i < f.length; i++) { const s = Math.max(-1, Math.min(1, f[i])); out[i] = s < 0 ? s * 0x8000 : s * 0x7fff; }
        ws.send(out.buffer);
      };
      src.connect(node);
      ref.current = { ws, ctx, stream };
      setActive(true);
    } catch (e: any) { setErr(e?.message ?? "microphone unavailable"); stop(); }
  }, [getText, setText, stop]);

  return { active, err, toggle: () => (ref.current ? stop() : start()) };
}
