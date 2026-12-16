# Generates the announcer and mascot lines with Kokoro (open weights, model files from the kokoro-onnx GitHub releases). Paths are the ones used to make docs/assets; adjust them.
import sys, soundfile as sf
from kokoro_onnx import Kokoro
k = Kokoro("/home/claude/tts/kokoro-v1.0.onnx", "/home/claude/tts/voices-v1.0.bin")
print(sorted(v for v in k.get_voices() if v.startswith(("am_", "bm_"))))
lines = {"lgtm": "Looooks gooood, to MEEE!", "bot": "L. G. T. M. BOT!", "lgtm2": "Looks good to me!"}
for v in ["am_onyx", "am_michael", "am_fenrir", "bm_george", "am_adam"]:
    for key, text in lines.items():
        a, sr = k.create(text, voice=v, speed=0.85, lang="en-us")
        sf.write(f"/home/claude/vo/{key}-{v}.wav", a, sr)
print("ok", sr)
import soundfile as sf
from kokoro_onnx import Kokoro
k = Kokoro("/home/claude/tts/kokoro-v1.0.onnx", "/home/claude/tts/voices-v1.0.bin")
for v in ["af_heart", "af_bella"]:
    a, sr = k.create("barely!", voice=v, speed=1.1, lang="en-us"); sf.write(f"/home/claude/vo/barely-{v}.wav", a, sr)
