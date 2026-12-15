"""Streaming speech-to-text. Provider-pluggable: add an adapter class and register it in ADAPTERS."""
import asyncio, json
from typing import AsyncIterator, Protocol
from urllib.parse import urlencode
from fastapi import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect
from .config import get_settings
from .core import get_setting
from .db import SessionLocal
from .security import consume_ticket, decrypt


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


ADAPTERS: dict[str, STTAdapter] = {"deepgram": DeepgramAdapter()}


async def stt_socket(ws: WebSocket, ticket: str) -> None:
    origin = ws.headers.get("origin", "")
    if (origin and origin not in get_settings().origins) or not consume_ticket(ticket):
        await ws.close(code=4401)
        return
    await ws.accept()
    async with SessionLocal() as s:
        cfg = await get_setting(s, "stt")
    key = decrypt(cfg.get("api_key_enc"))
    adapter = ADAPTERS.get(cfg.get("provider", "deepgram"))
    if not key or not adapter:
        await ws.send_json({"type": "error", "message": "Speech provider not configured (Settings → Voice)."})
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
