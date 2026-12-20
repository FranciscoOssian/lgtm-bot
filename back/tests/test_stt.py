"""Local Whisper adapter, no model, no network: a fake model + fake WebSocket check the utterance logic (partials, pause -> final, stop -> flush)."""
import asyncio
import json

import numpy as np

from app import stt


class FakeWS:
    def __init__(self, msgs):
        self.msgs, self.sent = list(msgs), []

    async def receive(self):
        return self.msgs.pop(0) if self.msgs else {"type": "websocket.disconnect"}

    async def send_json(self, d):
        self.sent.append(d)


def pcm(secs, amp):
    n = int(16000 * secs)
    return (np.sin(np.arange(n) / 8.0) * amp).astype(np.int16).tobytes()


def run(chunks):
    ad = stt.WhisperAdapter()
    ad._model = lambda size: object()                                          # no real model (instance attribute shadows the classmethod)
    ad._transcribe = lambda model, p, lang: f"{len(p) // 3200}"                # text = how many 0.1 s chunks were heard
    ws = FakeWS([{"type": "websocket.receive", "bytes": c} for c in chunks] + [{"type": "websocket.receive", "text": json.dumps({"type": "stop"})}])
    asyncio.run(ad.run(ws, "", {"model": "base", "language": "pt-BR"}))
    return ws.sent


def test_speech_then_pause_gives_partial_and_final():
    sent = run([pcm(0.1, 4000)] * 25 + [pcm(0.1, 0)] * 10)          # 2.5 s of speech, 1 s of silence
    assert sent[0] == {"type": "status", "state": "loading"} and sent[1] == {"type": "status", "state": "ready"}
    kinds = [m["type"] for m in sent[2:]]
    assert "partial" in kinds and kinds.count("final") == 1 and kinds[-1] == "final"


def test_silence_alone_sends_nothing():
    sent = run([pcm(0.1, 0)] * 30)
    assert [m["type"] for m in sent] == ["status", "status"]


def test_stop_flushes_unfinished_speech():
    sent = run([pcm(0.1, 4000)] * 8)                                 # speech, then the user taps stop
    assert sent[-1]["type"] == "final"


def test_status_without_library(monkeypatch):
    monkeypatch.setattr(stt, "_whisper_installed", lambda: False)
    class S: pass
    async def fake_get(s, k): return {}
    monkeypatch.setattr(stt, "get_setting", fake_get)
    st = asyncio.run(stt.status(S()))
    assert st.whisper.ready is False and "not installed" in st.whisper.detail and st.deepgram.ready is False
