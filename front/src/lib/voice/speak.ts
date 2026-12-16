"use client";
/** Voice OUT (calls). Like dictation, the engine is a per-device choice; cloud keys live on the server. One sentence per request, played in order. */
export type SpeakEngine = "browser" | "kokoro" | "openai" | "elevenlabs" | "deepgram";
export type SpeakCfg = { engine: SpeakEngine; voice?: string };
const KEY = "speak.v1";
export const SPEAK_ENGINES: SpeakEngine[] = ["browser", "kokoro", "openai", "elevenlabs", "deepgram"];
export function getSpeak(): SpeakCfg | null {
  try { const v = JSON.parse(localStorage.getItem(KEY) ?? "null"); return v && SPEAK_ENGINES.includes(v.engine) ? v : null; } catch { return null; }
}
export function setSpeak(v: SpeakCfg) { try { localStorage.setItem(KEY, JSON.stringify(v)); window.dispatchEvent(new Event("speak-changed")); } catch { /* private mode */ } }

export type Speaker = {
  say: (text: string) => void;          // queue a sentence
  stop: () => void;                     // barge-in: silence now and drop the queue
  idle: () => boolean;
  level: () => number;                  // 0..1 loudness of what is being said right now (drives the mouth)
  onSentence: (cb: (s: string | null) => void) => void;   // which sentence is being spoken (null = silent)
  onIdle: (cb: () => void) => void;
  close: () => void;
};

/** Splits streamed text into speakable sentences. Call push() with deltas and flush() at the end. */
export function sentenceSplitter(out: (s: string) => void) {
  let buf = "";
  const clean = (s: string) => s.replace(/[*_`#>]+/g, "").replace(/\[(.*?)\]\(.*?\)/g, "$1").replace(/\s+/g, " ").trim();
  return {
    push(d: string) {
      buf += d;
      for (;;) {
        const m = buf.match(/^([\s\S]*?[.!?…:;])(\s+|$)(?=\S|$)/);
        const cut = m && (m[2] || buf.length > m[1].length) ? m[0].length : buf.length > 220 ? buf.lastIndexOf(" ", 200) + 1 : -1;
        if (cut <= 0) break;
        const s = clean(buf.slice(0, cut)); buf = buf.slice(cut);
        if (s) out(s);
      }
    },
    flush() { const s = clean(buf); buf = ""; if (s) out(s); },
  };
}

export function createSpeaker(cfg: SpeakCfg, lang: string): Speaker {
  let sentenceCb: (s: string | null) => void = () => {}, idleCb = () => {};
  let level = 0, playing = false, gen = 0;
  const queue: { text: string; audio?: Promise<AudioBuffer | null> }[] = [];
  let ctx: AudioContext | null = null, analyser: AnalyserNode | null = null, src: AudioBufferSourceNode | null = null, raf = 0;
  const data = new Uint8Array(512);
  const meter = () => {
    if (analyser) { analyser.getByteTimeDomainData(data); let s = 0; for (const v of data) { const x = (v - 128) / 128; s += x * x; } level = Math.min(1, Math.sqrt(s / data.length) * 4.5); }
    raf = requestAnimationFrame(meter);
  };
  const server = cfg.engine !== "browser";
  const fetchAudio = async (text: string): Promise<AudioBuffer | null> => {
    const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, provider: cfg.engine, voice: cfg.voice ?? null, lang }) });
    if (!r.ok) { let m = `HTTP ${r.status}`; try { m = (await r.json()).detail ?? m; } catch { /* */ } throw new Error(m); }
    ctx ??= new AudioContext();
    return ctx.decodeAudioData(await r.arrayBuffer());
  };
  const next = async () => {
    if (playing) return;
    const item = queue.shift();
    if (!item) { sentenceCb(null); level = 0; idleCb(); return; }
    playing = true; const my = gen;
    sentenceCb(item.text);
    try {
      if (server) {
        const buf = await (item.audio ?? fetchAudio(item.text));
        if (my !== gen || !buf || !ctx) return;
        if (queue[0] && !queue[0].audio) queue[0].audio = fetchAudio(queue[0].text).catch(() => null);   // fetch the next sentence while this one plays
        await new Promise<void>((res) => {
          analyser ??= Object.assign(ctx!.createAnalyser(), { fftSize: 512 }); analyser.connect(ctx!.destination);
          src = ctx!.createBufferSource(); src.buffer = buf; src.connect(analyser); src.onended = () => res(); src.start();
          if (!raf) meter();
        });
      } else {
        await new Promise<void>((res) => {
          const u = new SpeechSynthesisUtterance(item.text); u.lang = lang;
          const v = speechSynthesis.getVoices().find((x) => x.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase())); if (v) u.voice = v;
          // no audio is exposed by speechSynthesis: the mouth follows a syllable-like pulse instead, bumped on word boundaries
          let t0 = performance.now(), bump = 0; const fake = () => { const t = (performance.now() - t0) / 1000; level = Math.max(0, 0.35 + 0.3 * Math.sin(t * 17) * Math.sin(t * 5.3) + bump); bump *= 0.85; raf = requestAnimationFrame(fake); };
          u.onboundary = () => { bump = 0.4; };
          const done = () => { cancelAnimationFrame(raf); raf = 0; level = 0; clearTimeout(guard); res(); };
          u.onend = done; u.onerror = done;
          const guard = setTimeout(done, 2500 + item.text.length * 110);   // some browsers never fire onend
          speechSynthesis.speak(u); fake();
        });
      }
    } catch (e) { console.warn("tts:", e); }
    finally { if (my === gen) { playing = false; level = 0; next(); } }
  };
  return {
    say(text) { queue.push({ text, audio: server && queue.length === 0 && !playing ? fetchAudio(text).catch(() => null) : undefined }); next(); },
    stop() { gen++; queue.length = 0; playing = false; level = 0; try { src?.stop(); } catch { /* */ } if (!server) speechSynthesis.cancel(); sentenceCb(null); },
    idle: () => !playing && queue.length === 0,
    level: () => level,
    onSentence(cb) { sentenceCb = cb; },
    onIdle(cb) { idleCb = cb; },
    close() { this.stop(); cancelAnimationFrame(raf); ctx?.close().catch(() => {}); },
  };
}
