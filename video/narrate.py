"""Synthesise a video's caption cues with Piper and place each one at its
cue time, so the voice lines up with the captions and the animation.

Reads CUES from the video HTML's `const CUES = [` block (single source of
truth), or from a JSON list of [start, end, text] with --cues, and writes a
mono WAV of --duration seconds. A line that runs longer than its slot is
re-synthesised slightly faster (never below 0.9x length) before anything
else. With no options it voices career-intel-3min.html exactly as before:

  python narrate.py narration.wav
  python narrate.py data\\skill-planner-narration.wav --cues data\\cues.json --duration 92 --min-cues 12
"""
import argparse
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice, SynthesisConfig

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("out", nargs="?", default=str(HERE / "narration.wav"))
ap.add_argument("--html", default=str(HERE / "career-intel-3min.html"), help="page whose `const CUES = [` block is read")
ap.add_argument("--cues", default=None, help="JSON list of [start, end, text]; used instead of --html")
ap.add_argument("--duration", type=float, default=180.0)
ap.add_argument("--min-cues", type=int, default=20)
args = ap.parse_args()
OUT = Path(args.out)
DURATION = args.duration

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


_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")


def num_words(n: int) -> str:
    """1000..9999 in words, so a count a video quotes is read as a number."""
    parts = [f"{_ONES[n // 1000]} thousand"]
    if n // 100 % 10:
        parts.append(f"{_ONES[n // 100 % 10]} hundred")
    if n % 100:
        parts.append("and " + _below_100(n % 100))
    return " ".join(parts)


def spoken(text: str) -> str:
    for pat, rep in SAY:
        text = re.sub(pat, rep, text)
    return re.sub(r"\b[1-9]\d{3}\b", lambda m: num_words(int(m.group())), text)


if args.cues:
    cues = [(float(a), float(b), str(t)) for a, b, t in json.loads(Path(args.cues).read_text(encoding="utf-8"))]
else:
    src = Path(args.html).read_text(encoding="utf-8")
    block = src[src.index("const CUES = [") : src.index("];", src.index("const CUES = ["))]
    cues = [(float(a), float(b), json.loads('"' + t + '"')) for a, b, t in re.findall(r'\[([\d.]+),\s*([\d.]+),\s*"((?:[^"\\]|\\.)*)"\]', block)]
assert len(cues) >= args.min_cues, f"parsed only {len(cues)} cues"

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
