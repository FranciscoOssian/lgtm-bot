"""Streaming speech-to-text. Provider-pluggable: add an adapter class and register it in ADAPTERS.

Two server-side engines: Deepgram (cloud, needs an API key) and Whisper through faster-whisper (runs inside this container, no key, audio never leaves
the machine). The browser-only engines (built-in Web Speech, Whisper in the page) never reach this module.
"""
import asyncio
import json
import logging
import os
from typing import Any, Protocol
from urllib.parse import urlencode

from fastapi import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect

from .config import get_settings
from .core import get_setting
from .db import SessionLocal
from .schemas import SttEngineStatus, SttStatus
from .security import consume_ticket, decrypt

log = logging.getLogger("stt")
SAMPLE_RATE = 16000
WHISPER_SIZES = ("tiny", "base", "small", "medium")
WHISPER_DIR = os.environ.get("WHISPER_DIR", "/data/whisper")
VOICED_RMS = 350          # int16 RMS above this counts as speech. Tuned by reasoning, NOT with a real microphone: expose it if it misfires
END_SILENCE_S = 0.8       # this much silence after speech finalises the utterance
PARTIAL_EVERY_S = 1.0     # how often the running utterance is re-transcribed for the live preview
MAX_UTTERANCE_S = 25      # force a final after this long so the re-transcribe cost stays bounded


class STTAdapter(Protocol):
    async def run(self, ws: WebSocket, api_key: str, cfg: dict) -> None: ...


class DeepgramAdapter:
    URL = "wss://api.deepgram.com/v1/listen"

    async def run(self, ws: WebSocket, api_key: str, cfg: dict) -> None:
        q = urlencode({"model": cfg.get("model", "nova-3"), "language": cfg.get("language", "pt-BR"), "encoding": "linear16",
                       "sample_rate": 16000, "channels": 1, "interim_results": "true", "smart_format": "true", "endpointing": 400})
        async with connect(f"{self.URL}?{q}", additional_headers={"Authorization": f"Token {api_key}"}, max_size=2**20) as dg:
            async def up():
                try:
                    while True:
                        msg = await ws.receive()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if msg.get("bytes"):
                            await dg.send(msg["bytes"])
                        elif msg.get("text") and json.loads(msg["text"]).get("type") == "stop":
                            break
                finally:
                    try:
                        await dg.send(json.dumps({"type": "CloseStream"}))
                    except Exception:
                        pass

            async def down():
                async for raw in dg:
                    try:
                        d = json.loads(raw)
                    except (TypeError, json.JSONDecodeError):
                        continue
                    alt = (d.get("channel") or {}).get("alternatives") or []
                    if d.get("type") == "Results" and alt and alt[0].get("transcript"):
                        await ws.send_json({"type": "final" if d.get("is_final") else "partial", "text": alt[0]["transcript"]})

            u, dn = asyncio.create_task(up()), asyncio.create_task(down())
            await asyncio.wait({u, dn}, return_when=asyncio.FIRST_COMPLETED)
            for t in (u, dn):
                t.cancel()


def _whisper_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


class WhisperAdapter:
    """Local transcription with faster-whisper (CPU, int8). Not a true streaming model: the running utterance is re-transcribed about once a second
    for the live preview, and finalised after a pause. First use downloads the model into WHISPER_DIR (a volume), which needs internet once."""
    needs_key = False
    _models: dict[str, Any] = {}

    @classmethod
    def _model(cls, size: str):
        if size not in cls._models:
            from faster_whisper import WhisperModel
            cls._models[size] = WhisperModel(size, device="cpu", compute_type="int8", download_root=WHISPER_DIR)
        return cls._models[size]

    @staticmethod
    def _transcribe(model, pcm: bytes, lang: str) -> str:
        import numpy as np
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segs, _ = model.transcribe(audio, language=lang.split("-")[0] or None, beam_size=1, vad_filter=False, condition_on_previous_text=False)
        return " ".join(x.text.strip() for x in segs).strip()

    async def run(self, ws: WebSocket, api_key: str, cfg: dict) -> None:
        import numpy as np
        size = cfg.get("model") if cfg.get("model") in WHISPER_SIZES else "base"
        lang = cfg.get("language", "pt-BR")
        await ws.send_json({"type": "status", "state": "loading"})
        model = await asyncio.to_thread(self._model, size)
        await ws.send_json({"type": "status", "state": "ready"})
        buf, voiced, silence, since_partial = bytearray(), False, 0.0, 0.0
        task: asyncio.Task | None = None

        async def say(kind: str, pcm: bytes):
            text = await asyncio.to_thread(self._transcribe, model, pcm, lang)
            if text:
                await ws.send_json({"type": kind, "text": text})

        async def finish():
            nonlocal buf, voiced, silence, since_partial, task
            if task and not task.done():
                await task
            if voiced and len(buf) > SAMPLE_RATE * 2 * 0.3:
                await say("final", bytes(buf))
            buf, voiced, silence, since_partial = bytearray(), False, 0.0, 0.0

        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("text") and json.loads(msg["text"]).get("type") == "stop":
                await finish()
                break
            chunk = msg.get("bytes")
            if not chunk:
                continue
            secs = len(chunk) / 2 / SAMPLE_RATE
            rms = float(np.sqrt(np.mean(np.frombuffer(chunk, dtype=np.int16).astype(np.float32) ** 2))) if chunk else 0.0
            buf += chunk
            if rms >= VOICED_RMS:
                voiced, silence = True, 0.0
            elif voiced:
                silence += secs
            if not voiced:
                del buf[: max(0, len(buf) - int(SAMPLE_RATE * 2 * 0.3))]   # keep a short pre-roll only
                continue
            since_partial += secs
            if silence >= END_SILENCE_S or len(buf) > SAMPLE_RATE * 2 * MAX_UTTERANCE_S:
                await finish()
            elif since_partial >= PARTIAL_EVERY_S and not (task and not task.done()):
                since_partial = 0.0
                task = asyncio.create_task(say("partial", bytes(buf)))


ADAPTERS: dict[str, STTAdapter] = {"deepgram": DeepgramAdapter(), "whisper": WhisperAdapter()}


async def status(s) -> SttStatus:
    cfg = await get_setting(s, "stt")
    has_key = bool(decrypt(cfg.get("api_key_enc")))
    ok = _whisper_installed()
    return SttStatus(deepgram=SttEngineStatus(ready=has_key, detail="" if has_key else "no API key"),
                     whisper=SttEngineStatus(ready=ok, detail="" if ok else "faster-whisper is not installed in this image"))


async def stt_socket(ws: WebSocket, ticket: str, provider: str | None = None, model: str | None = None, lang: str | None = None) -> None:
    """provider/model/lang come from the device (each device picks its own engine); the API key always comes from the stored config."""
    origin = ws.headers.get("origin", "")
    if (origin and origin not in get_settings().origins) or not consume_ticket(ticket):
        await ws.close(code=4401)
        return
    await ws.accept()
    async with SessionLocal() as s:
        cfg = await get_setting(s, "stt")
    if provider in ADAPTERS:
        cfg = {**cfg, "provider": provider}
    if model and len(model) <= 40 and model.replace("-", "").replace(".", "").replace("_", "").isalnum():
        cfg = {**cfg, "model": model}
    elif provider:   # a provider chosen by the device must not inherit another provider's stored model name
        cfg = {k: v for k, v in cfg.items() if k != "model"}
    if lang and len(lang) <= 12 and lang.replace("-", "").isalnum():
        cfg = {**cfg, "language": lang}
    key = decrypt(cfg.get("api_key_enc"))
    adapter = ADAPTERS.get(cfg.get("provider", "deepgram"))
    needs_key = getattr(adapter, "needs_key", True)
    if not adapter or (needs_key and not key) or (not needs_key and not _whisper_installed()):
        await ws.send_json({"type": "error", "message": "This voice engine is not ready yet. Open Settings → Voice."})
        await ws.close()
        return
    try:
        await adapter.run(ws, key, cfg)
    except WebSocketDisconnect:
        pass
    except Exception as e:  # never leak provider details/keys
        try:
            await ws.send_json({"type": "error", "message": f"transcription failed ({type(e).__name__})"})
        except Exception:
            pass
    try:
        await ws.close()
    except Exception:
        pass
