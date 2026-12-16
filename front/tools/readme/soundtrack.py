"""Soundtrack for the lgtm-bot promo (numpy/scipy only). Reads events.json from video.mjs, voices from $AUDIO_DIR (vo-lgtm.wav, vo-bot.wav, vo-barely.wav; see voices.py), writes $AUDIO_DIR/mix.wav. Voice processing (ffmpeg): announcer = rubberband pitch 0.87, EQ, soft clip, compressor, arena echo; mascot = pitch 1.6. Mux: ffmpeg -i video.mp4 -i mix.m4a -c:v copy.: 128 BPM, cute bells vs. a brutal fight-game drop, SFX synced to the video's events."""
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve
import json, os
HERE = os.path.dirname(os.path.abspath(__file__)); AUD = os.environ.get("AUDIO_DIR", os.path.join(HERE, "audio"))
EV = json.load(open(os.path.join(HERE, "events.json")))           # written by video.mjs: scene times + sound cues
SR = 48000; BAR = 1.875; BEAT = BAR / 4; DUR = EV["dur"]; NB = round(DUR / BAR)
JOKE = round(EV["scenes"][-2][0] / BAR); END = round(EV["scenes"][-1][0] / BAR)   # the joke's first bar, the end card's first bar
SLAM = (JOKE + 2) * BAR
rng = np.random.default_rng(7)
N = int(DUR * SR) + SR
music = np.zeros((N, 2)); sfx = np.zeros((N, 2)); vo = np.zeros((N, 2))
t_ = lambda d: np.arange(int(d * SR)) / SR
def bp(x, lo, hi): return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)
def hp(x, f): return sosfilt(butter(2, f, "high", fs=SR, output="sos"), x)
def lp(x, f): return sosfilt(butter(2, f, "low", fs=SR, output="sos"), x)
def add(bus, x, at, g=1.0, pan=0.0):
    i = int(at * SR)
    if i >= len(bus): return
    x = x[: len(bus) - i]
    if x.ndim == 1: x = np.stack([x * (1 - max(pan, 0)), x * (1 + min(pan, 0))], 1)
    bus[i:i + len(x)] += x * g
note = lambda n: 440 * 2 ** ((n - 69) / 12)
# ---------------- instruments ----------------
def kick(big=False):
    t = t_(0.5 if big else 0.32); f = 45 + 120 * np.exp(-t * 35); ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-t * (6 if big else 10)); x[:200] += rng.normal(0, .5, 200) * np.linspace(1, 0, 200)
    return np.tanh(x * (2.2 if big else 1.4))
def clap(big=False):
    t = t_(0.35); n = bp(rng.normal(0, 1, len(t)), 900, 3500); env = np.zeros(len(t))
    for d in (0, .011, .023): env += (t >= d) * np.exp(-np.clip(t - d, 0, None) * (14 if big else 22))
    return n * env * 0.7
def hat(o=False): t = t_(0.18 if o else 0.05); return hp(rng.normal(0, 1, len(t)), 7500) * np.exp(-t * (18 if o else 70)) * 0.35
def bell(n, d=0.6, bright=1.0):
    t = t_(d); f = note(n)
    return (np.sin(2 * np.pi * f * t) + 0.35 * bright * np.sin(2 * np.pi * f * 2.01 * t) * np.exp(-t * 9) + 0.15 * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t * 20)) * np.exp(-t * 5.5) * 0.28
def pluck_bass(n, d):
    t = t_(d); f = note(n); x = 2 * ((f * t) % 1) - 1
    return (lp(x, 520) + lp(x, 2200) * 0.5 * np.exp(-t * 18)) * np.minimum(1, t * 400) * np.exp(-t * 3) * 0.45
def b808(n, d, slide_from=None):
    t = t_(d); f = np.full(len(t), note(n))
    if slide_from is not None: f = note(n) + (note(slide_from) - note(n)) * np.exp(-t * 14)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.minimum(1, t * 300) * np.exp(-t * 1.2)
    return np.tanh(x * 3.5) * 0.55
def pad(ns, d):
    t = t_(d); x = sum(2 * ((note(n) * (1 + dt) * t) % 1) - 1 for n in ns for dt in (-0.004, 0.004))
    return lp(x, 1400) * np.minimum(1, t / 0.4) * np.minimum(1, (d - t) / 0.3) * 0.05
# ---------------- sfx ----------------
def whoosh(d=0.6, up=True):
    t = t_(d); n = rng.normal(0, 1, len(t)); out = np.zeros(len(t)); ch = 1024
    for i in range(0, len(t), ch):
        p = i / len(t); c = 400 + (5000 if up else 3000) * (p if up else 1 - p)
        out[i:i + ch] = bp(n[i:i + ch], c * 0.6, min(c * 1.6, 20000))
    return out * np.sin(np.pi * t / d) ** 2 * 0.5
def boing():
    t = t_(0.5); f = 330 + 260 * (1 - np.exp(-t * 10)) + 45 * np.sin(2 * np.pi * 16 * t) * np.exp(-t * 5)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7) * 0.45
def pop(f0=900): t = t_(0.09); f = f0 * (1 - 0.5 * t / 0.09); return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45) * 0.45
def tick(): t = t_(0.02); return hp(rng.normal(0, 1, len(t)), 3000) * np.exp(-t * 300) * 0.5
def chime(): x = np.zeros(int(0.9 * SR)); x[:] += np.pad(bell(88, 0.8, 1.5), (0, len(x) - int(0.8 * SR))); y = bell(95, 0.8, 1.5); x[int(0.09 * SR):int(0.09 * SR) + len(y)] += y; return x * 1.3
def riser(d):
    t = t_(d); n = rng.normal(0, 1, len(t)); out = np.zeros(len(t)); ch = 1024
    for i in range(0, len(t), ch): c = 300 + 9000 * (i / len(t)) ** 2; out[i:i + ch] = bp(n[i:i + ch], c * 0.7, min(c * 1.4, 20000))
    tone = np.sin(2 * np.pi * np.cumsum(110 * 2 ** (3 * t / d)) / SR) * 0.25
    return (out * 0.5 + tone) * (t / d) ** 1.6
def boom():
    t = t_(2.4); sub = np.sin(2 * np.pi * np.cumsum(32 + 80 * np.exp(-t * 9)) / SR) * np.exp(-t * 1.6)
    crack = lp(rng.normal(0, 1, len(t)), 5000) * np.exp(-t * 9)
    return np.tanh((sub * 1.4 + crack * 0.9) * 2) * 0.95
def reverb(x, secs=2.2, wet=0.35):
    ir = rng.normal(0, 1, int(secs * SR)) * np.exp(-np.arange(int(secs * SR)) / SR * (6.9 / secs)); ir = lp(ir, 6000); ir /= np.abs(ir).sum() ** 0.5 * 6
    out = np.stack([fftconvolve(x[:, c], ir)[: len(x)] for c in range(2)], 1); return x + out * wet
# ---------------- arrangement ----------------
PROG = [57, 53, 48, 55]           # Am F C G
CH = {57: [69, 72, 76], 53: [65, 69, 72], 48: [64, 67, 72], 55: [67, 71, 74]}
MEL = [[81, None, 84, 81, 79, None, 76, None], [77, None, 81, None, 84, 81, None, 77], [79, None, 76, 79, 84, None, 79, None], [83, None, 79, None, 74, 79, 83, None]]
for bar in range(NB):
    b0 = bar * BAR; root = PROG[bar % 4]
    dark = JOKE <= bar < JOKE + 2; brutal = JOKE + 2 <= bar < JOKE + 4; cute = not (dark or brutal)
    if bar < 2:   # intro: pad + bells only
        add(music, pad(CH[root], BAR), b0, 1.0)
        for i, n in enumerate(MEL[bar % 4]):
            if n: add(music, bell(n, 0.5), b0 + i * BEAT / 2, 0.8, pan=0.3 * (-1) ** i)
        continue
    if cute:
        lift = 10 <= bar < JOKE       # second half of the tour: busier hats, a lower echo of the bells
        add(music, pad(CH[root], BAR), b0, 0.8)
        for k in range(4): add(music, kick(), b0 + k * BEAT, 0.9)
        for k in (1, 3): add(music, clap(), b0 + k * BEAT, 0.5)
        for k in range(16 if lift else 8): add(music, hat(k % 2 == 1), b0 + k * BEAT / (4 if lift else 2), (0.35 if k % 2 else 0.2) if lift else (0.5 if k % 2 else 0.3), pan=0.25)
        for k in range(4): add(music, pluck_bass(root - 12 + (12 if k == 3 else 0), BEAT * 0.45), b0 + k * BEAT + BEAT / 2, 0.9)
        for i, n in enumerate(MEL[bar % 4]):
            if n:
                add(music, bell(n), b0 + i * BEAT / 2, 0.75, pan=0.3 * (-1) ** i)
                if lift: add(music, bell(n - 12, 0.5, 0.6), b0 + i * BEAT / 2 + BEAT / 4, 0.35, pan=-0.35 * (-1) ** i)
    if dark:      # half-time, sub drone, then a snare roll
        add(music, b808(33, BAR * 0.98), b0, 0.6)
        add(music, kick(True), b0, 0.9); add(music, clap(True), b0 + 2 * BEAT, 0.6)
        if bar == JOKE:
            for k in range(16): add(music, hat(), b0 + k * BEAT / 4, 0.25, pan=-0.2)
        else:
            for k in range(28): add(music, clap(), b0 + BAR * (1 - (1 - k / 28) ** 1.6) * 0.97, 0.25 + 0.4 * k / 28)
    if brutal:    # the drop: distorted 808s, big kicks
        for (bt, n, sl) in [(0, 33, None), (0.75, 33, None), (1.5, 36, 33), (2.5, 31, 36), (3.25, 33, None)]: add(music, b808(n, BEAT * 0.9, sl), b0 + bt * BEAT, 0.9)
        for bt in (0, 1.5, 2, 3.5): add(music, kick(True), b0 + bt * BEAT, 1.0)
        for bt in (1, 3): add(music, clap(True), b0 + bt * BEAT, 0.8)
        for k in range(8): add(music, hat(k % 2 == 1), b0 + k * BEAT / 2, 0.35)
music = reverb(music, 1.6, 0.18)
add(music, riser(1.85), SLAM - 1.9, 0.7)
def gap(a, b, fade=0.01):
    i, j = int(a * SR), int(b * SR); g = np.ones(N); g[i:j] = 0; f = int(fade * SR); g[i - f:i] = np.linspace(1, 0, f); g[j:j + f] = np.linspace(0, 1, f); return g[:, None]
music *= gap(SLAM - 0.08, SLAM)
music *= gap(SLAM + 2.12, SLAM + 2.8125, 0.03)       # record stop for "*barely"
STOP = (NB - 1) * BAR
music[int(STOP * SR):] = 0                            # the groove stops dead on the last bar...
hit = np.zeros((int(1.9 * SR), 2)); add(hit, kick(True), 0, 1.1); add(hit, boom()[: int(1.6 * SR)], 0, 0.5)
for n in (69, 72, 76, 81): add(hit, bell(n, 1.8), 0, 0.7)
add(music, reverb(hit, 1.8, 0.4), STOP)               # ...and one big chord rings out
# ---------------- sfx: the video's cues ----------------
def ring():
    x = np.zeros(int(0.9 * SR))
    for k in range(4): y = bell(88 if k % 2 == 0 else 84, 0.3, 1.2); i = int(k * 0.11 * SR); x[i:i + len(y)] += y[: len(x) - i]
    return x * 1.2
CUE = {"whoosh": lambda: (whoosh(0.62), 0.8), "whoosh_s": lambda: (whoosh(0.4), 0.3), "swish": lambda: (whoosh(0.9), 0.35), "swish_s": lambda: (whoosh(0.5, False), 0.25),
       "click": lambda: (tick() + np.pad(pop(500) * 0.5, (0, max(0, len(tick()) - len(pop(500)))))[: len(tick())], 1.0), "chime": lambda: (chime(), 0.7), "pop": lambda: (pop(700 + rng.integers(0, 300)), 0.5),
       "pop_hi": lambda: (pop(1300 + rng.integers(0, 300)), 0.3), "key": lambda: (tick(), 0.22), "boing": lambda: (boing(), 0.9), "tick": lambda: (tick(), 0.6), "ring": lambda: (ring(), 0.6)}
for e in EV["events"]:
    x, g = CUE[e["k"]](); add(sfx, x, e["t"], g, pan=float(rng.uniform(-0.3, 0.3)))
    if e["k"] == "click": add(sfx, pop(500), e["t"], 0.5)
J = EV["scenes"][-2][0]; E = EV["scenes"][-1][0]
for k in range(40): add(sfx, tick(), J + 0.3 + 1.9 * (k / 40) ** 0.7, 0.35)     # the line counter
add(sfx, whoosh(0.3, False), SLAM - 0.3, 0.9)                                    # stamp falling
add(sfx, boom(), SLAM, 1.0)                                                       # SLAM
add(sfx, pop(600), SLAM + 2.25, 0.5)                                              # "barely" bubble
add(sfx, boing(), E + 0.2, 0.8); add(sfx, tick(), E + 2.4, 0.7); add(sfx, chime(), E + 2.45, 0.5)
sfx = reverb(sfx, 1.2, 0.2)
# ---------------- voices ----------------
def load(p):
    x, sr = sf.read(p); assert sr == SR; return x if x.ndim == 2 else np.stack([x, x], 1)
lg, bt, br = (load(os.path.join(AUD, f"vo-{n}.wav")) for n in ("lgtm", "bot", "barely"))
add(vo, lg, SLAM, 1.0); add(vo, br, SLAM + 2.22, 1.7); add(vo, bt, E + 0.75, 0.9)
duck = np.ones(N)
for a, d in ((SLAM, len(lg) / SR), (E + 0.75, len(bt) / SR)):
    i, j = int(a * SR), int((a + d) * SR); duck[i:j] = 0.4; r = int(0.25 * SR); duck[j:j + r] = np.linspace(0.4, 1, r)
music *= duck[:, None]
mix = music * 0.75 + sfx * 0.9 + vo * 1.15
mix = mix[: int(DUR * SR)]
f = int(0.6 * SR); mix[-f:] *= np.linspace(1, 0, f)[:, None]
mix = np.tanh(mix * 1.1) / np.tanh(1.1)
mix /= np.abs(mix).max() / 0.95
sf.write(os.path.join(AUD, "mix.wav"), mix.astype(np.float32), SR)
print("ok", mix.shape[0] / SR)
