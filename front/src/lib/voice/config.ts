/** Voice settings live on the DEVICE (a phone and a PC have different microphones and browsers). Only provider keys live on the server. */
export type Engine = "browser" | "whisper" | "deepgram";
export type VoiceCfg = { engine: Engine; lang: string; model?: string };
const KEY = "voice.v1";

export const LANGS: [string, string][] = [["pt-BR", "Português"], ["en-US", "English"], ["es-ES", "Español"], ["fr-FR", "Français"], ["de-DE", "Deutsch"]];
export const WHISPER_MODELS: [string, string, string][] = [["tiny", "Tiny", "Fastest, least accurate"], ["base", "Base", "A good start"], ["small", "Small", "Better, slower on CPU"]];

export const deviceLang = () => { const l = typeof navigator !== "undefined" ? navigator.language : "en-US"; return LANGS.find(([c]) => c.toLowerCase() === l.toLowerCase())?.[0] ?? LANGS.find(([c]) => c.startsWith(l.slice(0, 2)))?.[0] ?? "en-US"; };

export function getVoice(): VoiceCfg | null {
  try { const v = JSON.parse(localStorage.getItem(KEY) ?? "null"); return v && ["browser", "whisper", "deepgram"].includes(v.engine) ? v : null; } catch { return null; }
}
export function setVoice(v: VoiceCfg) { try { localStorage.setItem(KEY, JSON.stringify(v)); window.dispatchEvent(new Event("voice-changed")); } catch { /* private mode */ } }

export const speechCtor = (): (new () => any) | null => { const w = window as any; return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null; };
