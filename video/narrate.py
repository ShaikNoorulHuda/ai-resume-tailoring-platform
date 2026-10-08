"""Synthesise the video's caption cues with Piper and place each one at its
cue time, so the voice lines up with the captions and the animation.

Reads CUES straight from the video HTML (single source of truth), writes a
180 s mono WAV. A line that runs longer than its slot is re-synthesised
slightly faster (never below 0.9x length) before anything else.
"""
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice, SynthesisConfig

HERE = Path(__file__).resolve().parent
HTML = Path(r"E:\career-intel-platform\video\career-intel-3min.html")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "narration.wav"
DURATION = 180.0

# Spoken forms for things a TTS voice would read badly.
SAY = [
    (r"\b858\b", "eight hundred and fifty-eight"),
    (r"\b307\b", "three hundred and seven"),
    (r"\b26\b", "twenty-six"),
    (r"\b16\b", "sixteen"),
    (r"\bG-Research\b", "G Research"),
    (r"\bATS\b", "A T S"),
    (r"\bCV\b", "C V"),
    (r"\bCVs\b", "C Vs"),
    (r"\bNext\.js\b", "Next J S"),
    (r"\bFastAPI\b", "Fast A P I"),
    (r"\bSQLAlchemy\b", "S Q L Alchemy"),
    (r"\bPDF\b", "P D F"),
    (r"[\u201c\u201d\"]", ""),
]


def spoken(text: str) -> str:
    for pat, rep in SAY:
        text = re.sub(pat, rep, text)
    return text


src = HTML.read_text(encoding="utf-8")
block = src[src.index("const CUES = [") : src.index("];", src.index("const CUES = ["))]
cues = [(float(a), float(b), json.loads('"' + t + '"')) for a, b, t in re.findall(r'\[([\d.]+),\s*([\d.]+),\s*"((?:[^"\\]|\\.)*)"\]', block)]
assert len(cues) >= 20, f"parsed only {len(cues)} cues"

voice = PiperVoice.load(str(HERE / "en_GB-cori-high.onnx"))
rate = voice.config.sample_rate


def synth(text: str, length_scale: float) -> np.ndarray:
    cfg = SynthesisConfig(length_scale=length_scale, noise_scale=0.6, noise_w_scale=0.7)
    parts = [chunk.audio_float_array for chunk in voice.synthesize(text, syn_config=cfg)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


track = np.zeros(int(DURATION * rate), dtype=np.float32)
report = []
for i, (start, end, text) in enumerate(cues):
    next_start = cues[i + 1][0] if i + 1 < len(cues) else DURATION
    slot = next_start - start - 0.15
    scale = 1.0
    audio = synth(spoken(text), scale)
    if len(audio) / rate > slot:
        scale = max(0.9, slot / (len(audio) / rate))
        audio = synth(spoken(text), scale)
    begin = int(start * rate)
    end_i = min(len(track), begin + len(audio))
    track[begin:end_i] += audio[: end_i - begin]
    dur = len(audio) / rate
    report.append((start, dur, slot, scale, dur > slot))

peak = float(np.max(np.abs(track))) or 1.0
track = track / peak * 0.89  # about -1 dBFS
with wave.open(str(OUT), "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes((track * 32767).astype(np.int16).tobytes())

over = [r for r in report if r[4]]
print(f"{len(cues)} lines, sample rate {rate}, wrote {OUT}")
for start, dur, slot, scale, overflow in report:
    flag = "  OVERFLOW" if overflow else ""
    print(f"  {start:6.1f}s  speech {dur:4.1f}s / slot {slot:4.1f}s  speed x{1 / scale:.2f}{flag}")
print(f"overflowing lines: {len(over)}")
