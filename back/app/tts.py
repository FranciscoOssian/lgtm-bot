"""Text-to-speech for voice calls. Provider-pluggable, one sentence per request (the call speaks while the model still writes).

Engines: Kokoro (open weights, runs inside this container, no key; model files ~350 MB are downloaded once from the kokoro-onnx GitHub
releases into TTS_DIR) and three clouds that need a key: any OpenAI-compatible /audio/speech endpoint, ElevenLabs, Deepgram Aura.
The browser's own speechSynthesis never reaches this module.
"""
import asyncio
import io
import logging
import os
import wave
from collections import OrderedDict

import httpx

from .core import get_setting
from .schemas import SttEngineStatus, TtsStatus
from .security import decrypt

log = logging.getLogger("tts")
TTS_DIR = os.environ.get("TTS_DIR", "/data/kokoro")
KOKORO_FILES = {  # same files the kokoro-onnx README points to
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
# Voice lists. Kokoro's come from its voices file; the cloud lists are a starting set written from documentation, NOT checked against live APIs.
VOICES = {
    "openai": ["alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"],
    "deepgram": ["aura-2-thalia-en", "aura-2-andromeda-en", "aura-2-apollo-en", "aura-2-orion-en"],
    "elevenlabs": [],  # fetched from the account when a key is set
}
CLOUD = ("openai", "elevenlabs", "deepgram")
MAX_CHARS = 600


class TtsError(Exception):
    pass


# ---------------------------------------------------------------- kokoro (local)
_kokoro = None
_download = {"state": "idle", "pct": 0, "error": ""}


def _kokoro_installed() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
        return True
    except Exception:
        return False


def _kokoro_files_ready() -> bool:
    return all(os.path.exists(os.path.join(TTS_DIR, f)) for f in KOKORO_FILES)


async def download_kokoro() -> None:
    """Fetch the model files once (background task). Writes to *.part and renames, so a stopped download is never used."""
    if _download["state"] == "downloading" or _kokoro_files_ready():
        return
    _download.update(state="downloading", pct=0, error="")
    try:
        os.makedirs(TTS_DIR, exist_ok=True)
        total_files = len(KOKORO_FILES)
        for n, (name, url) in enumerate(KOKORO_FILES.items()):
            dest = os.path.join(TTS_DIR, name)
            if os.path.exists(dest):
                continue
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True) as c, c.stream("GET", url) as r:
                r.raise_for_status()
                size, got = int(r.headers.get("content-length") or 0), 0
                with open(dest + ".part", "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        f.write(chunk)
                        got += len(chunk)
                        if size:
                            _download["pct"] = int(100 * (n + got / size) / total_files)
            os.replace(dest + ".part", dest)
        _download.update(state="done", pct=100)
    except Exception as e:  # noqa: BLE001 - reported through /tts/status
        _download.update(state="error", error=f"{type(e).__name__}: {str(e)[:160]}")
        log.warning("kokoro download failed: %s", e)


def _kokoro_model():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(os.path.join(TTS_DIR, "kokoro-v1.0.onnx"), os.path.join(TTS_DIR, "voices-v1.0.bin"))
    return _kokoro


def _wav(samples, sr: int) -> bytes:
    import numpy as np
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
    return buf.getvalue()


def kokoro_lang(lang: str) -> str:
    l = (lang or "en").lower()
    return {"pt": "pt-br", "es": "es", "fr": "fr-fr", "it": "it", "ja": "ja", "zh": "cmn", "hi": "hi"}.get(l.split("-")[0], "en-us")


def kokoro_voices() -> list[str]:
    if not (_kokoro_installed() and _kokoro_files_ready()):
        return ["pm_alex", "pf_dora", "am_michael", "af_heart"]
    return sorted(_kokoro_model().get_voices())


async def _kokoro_say(text: str, voice: str, lang: str) -> tuple[bytes, str]:
    if not _kokoro_installed():
        raise TtsError("kokoro-onnx is not installed in this image")
    if not _kokoro_files_ready():
        asyncio.create_task(download_kokoro())
        raise TtsError("the voice model is downloading; try again in a minute")
    def run():
        k = _kokoro_model()
        v = voice if voice in k.get_voices() else ("pm_alex" if kokoro_lang(lang) == "pt-br" else "am_michael")
        a, sr = k.create(text, voice=v, speed=1.05, lang=kokoro_lang(lang))
        return _wav(a, sr)
    return await asyncio.to_thread(run), "audio/wav"


# ---------------------------------------------------------------- clouds
async def _cloud(provider: str, text: str, voice: str | None, cfg: dict) -> tuple[bytes, str]:
    key = decrypt((cfg.get("keys") or {}).get(provider))
    if provider == "deepgram" and not key:   # the dictation key works for Aura too
        key = decrypt(cfg.get("_stt_key"))
    if not key:
        raise TtsError(f"no API key for {provider}")
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, read=30)) as c:
        if provider == "openai":
            base = (cfg.get("openai_base") or "https://api.openai.com/v1").rstrip("/")
            r = await c.post(f"{base}/audio/speech", headers={"Authorization": f"Bearer {key}"},
                             json={"model": cfg.get("openai_model") or "gpt-4o-mini-tts", "voice": voice or "alloy", "input": text, "response_format": "mp3"})
        elif provider == "elevenlabs":
            r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice or '21m00Tcm4TlvDsZ63ji'}", params={"output_format": "mp3_44100_128"},
                             headers={"xi-api-key": key}, json={"text": text, "model_id": cfg.get("elevenlabs_model") or "eleven_flash_v2_5"})
        else:
            r = await c.post("https://api.deepgram.com/v1/speak", params={"model": voice or "aura-2-thalia-en"}, headers={"Authorization": f"Token {key}"}, json={"text": text})
    if r.status_code >= 400:
        raise TtsError(f"{provider} answered HTTP {r.status_code}: {r.text[:160]}")
    return r.content, r.headers.get("content-type", "audio/mpeg").split(";")[0]


async def elevenlabs_voices(cfg: dict) -> list[str]:
    key = decrypt((cfg.get("keys") or {}).get("elevenlabs"))
    if not key:
        return []
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": key})
        return [f"{v['voice_id']}:{v.get('name', '')}" for v in r.json().get("voices", [])][:60]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- public
_cache: "OrderedDict[tuple, tuple[bytes, str]]" = OrderedDict()


async def speak(s, provider: str, text: str, voice: str | None, lang: str) -> tuple[bytes, str]:
    text = " ".join(text.split())[:MAX_CHARS]
    if not text:
        raise TtsError("nothing to say")
    k = (provider, voice, lang, text)
    if k in _cache:
        _cache.move_to_end(k)
        return _cache[k]
    if provider == "kokoro":
        out = await _kokoro_say(text, voice or "", lang)
    elif provider in CLOUD:
        cfg = await get_setting(s, "tts")
        cfg = {**cfg, "_stt_key": (await get_setting(s, "stt")).get("api_key_enc")}
        out = await _cloud(provider, text, voice, cfg)
    else:
        raise TtsError("unknown provider")
    _cache[k] = out
    if len(_cache) > 64:
        _cache.popitem(last=False)
    return out


_warming = False


async def warm() -> None:
    """Load Kokoro in the background so the first spoken sentence of a call doesn't pay the ~10 s load."""
    global _warming
    if _kokoro is not None or _warming or not (_kokoro_installed() and _kokoro_files_ready()):
        return
    _warming = True
    try:
        await asyncio.to_thread(_kokoro_model)
    finally:
        _warming = False


async def status(s) -> TtsStatus:
    cfg, stt = await get_setting(s, "tts"), await get_setting(s, "stt")
    keys = cfg.get("keys") or {}
    has = lambda p: bool(decrypt(keys.get(p)))
    if not _kokoro_installed():
        kok = SttEngineStatus(ready=False, detail="kokoro-onnx is not installed in this image")
    elif _kokoro_files_ready():
        asyncio.create_task(warm())
        kok = SttEngineStatus(ready=True, detail="" if _kokoro is not None else "loading the voice")
    elif _download["state"] == "downloading":
        kok = SttEngineStatus(ready=False, detail=f"downloading the voice model, {_download['pct']}%")
    elif _download["state"] == "error":
        kok = SttEngineStatus(ready=False, detail=f"download failed: {_download['error']}")
    else:
        kok = SttEngineStatus(ready=False, detail="needs a one-time download (~350 MB)")
    dg = has("deepgram") or bool(decrypt(stt.get("api_key_enc")))
    return TtsStatus(kokoro=kok, openai=SttEngineStatus(ready=has("openai"), detail="" if has("openai") else "no API key"),
                     elevenlabs=SttEngineStatus(ready=has("elevenlabs"), detail="" if has("elevenlabs") else "no API key"),
                     deepgram=SttEngineStatus(ready=dg, detail="" if dg else "no API key"))
