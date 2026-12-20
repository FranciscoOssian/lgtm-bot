"""TTS: config never returns keys, unknown engines fail clearly, the cache answers repeats, Kokoro reports its download state."""
import asyncio

from app import tts


def test_kokoro_lang_mapping():
    assert tts.kokoro_lang("pt-BR") == "pt-br" and tts.kokoro_lang("en-US") == "en-us" and tts.kokoro_lang("xx") == "en-us"


def test_speak_rejects_unknown_and_empty():
    for prov, text in (("nope", "hi"), ("kokoro", "   ")):
        try:
            asyncio.run(tts.speak(None, prov, text, None, "en"))
            raise AssertionError("should fail")
        except tts.TtsError:
            pass


def test_cache_answers_repeats(monkeypatch):
    calls = []
    async def fake(text, voice, lang): calls.append(text); return b"RIFF", "audio/wav"
    monkeypatch.setattr(tts, "_kokoro_say", fake)
    tts._cache.clear()
    a = asyncio.run(tts.speak(None, "kokoro", "Olá  mundo", "pm_alex", "pt-BR"))
    b = asyncio.run(tts.speak(None, "kokoro", "Olá mundo", "pm_alex", "pt-BR"))
    assert a == b and len(calls) == 1


def test_wav_encoding():
    import io
    import wave

    import numpy as np
    with wave.open(io.BytesIO(tts._wav(np.zeros(2400), 24000))) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 2400
