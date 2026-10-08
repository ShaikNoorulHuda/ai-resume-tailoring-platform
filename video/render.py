"""Render a seekable HTML animation to MP4, frame by frame.

The page must expose `window.DURATION` (seconds) and `window.seek(t)`, which
draws the exact state at time t. No wall-clock animation is used, so every
frame is deterministic.

Usage:  python render.py [html] [out.mp4] [--fps 30] [--from 0] [--to END]
Needs:  pip install playwright && python -m playwright install chromium
        ffmpeg on PATH
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("html", nargs="?", default=str(here / "index.html"))
ap.add_argument("out", nargs="?", default=str(here / "out.mp4"))
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--from", dest="t0", type=float, default=0.0)
ap.add_argument("--to", dest="t1", type=float, default=None)
ap.add_argument("--still", type=float, default=None, help="save one PNG at this time and exit")
args = ap.parse_args()

W, H = 1920, 1080

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    page.goto(Path(args.html).resolve().as_uri())
    page.wait_for_function("window.READY === true", timeout=60000)
    duration = page.evaluate("window.DURATION")

    if args.still is not None:
        page.evaluate(f"window.seek({args.still})")
        png = Path(args.out).with_suffix(f".{args.still:05.1f}s.png")
        page.screenshot(path=str(png))
        print(png)
        browser.close()
        sys.exit(0)

    t1 = duration if args.t1 is None else args.t1
    n = int(round((t1 - args.t0) * args.fps))
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(args.fps),
         "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out],
        stdin=subprocess.PIPE,
    )
    start = time.time()
    for i in range(n):
        page.evaluate(f"window.seek({args.t0 + i / args.fps})")
        ff.stdin.write(page.screenshot(type="jpeg", quality=95))
        if i % 150 == 0:
            print(f"frame {i}/{n}  {time.time() - start:.0f}s", flush=True)
    ff.stdin.close()
    ff.wait()
    browser.close()
    print(f"wrote {args.out} ({n} frames) in {time.time() - start:.0f}s")
