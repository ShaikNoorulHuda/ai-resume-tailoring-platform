"""Screenshot the running Skill Planner for scene 6 of the video.

Starts the real backend (uvicorn, backend venv) and the built frontend
(`next start`) as child processes on spare ports, opens /skill-planner as
the chosen account and saves video/assets/skill-planner.png at 1920x1080.
The access token comes from the backend's own create_access_token and is
only held in memory. Build the frontend first (`npx next build`).

  C:\\Python314\\python.exe video\\skill-planner\\screenshot.py --email EMAIL [--db PATH] [--skill NAME]

--db defaults to backend/career_intel.db; pass video/data/capture-demo.db
when the capture used --demo-jobs, so the page shows the captured data.
"""
import argparse
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
PY = str(BACKEND / "venv" / "Scripts" / "python.exe")
NPX = "npx.cmd" if sys.platform == "win32" else "npx"
OUT = ROOT / "video" / "assets" / "skill-planner.png"
API_PORT, WEB_PORT = 8124, 3124


def listening(port: int) -> bool:
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as sock:
                sock.settimeout(1)
                if sock.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def wait_for_port(port: int, proc: subprocess.Popen, name: str, seconds: int = 120) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            sys.exit(f"{name} exited with code {proc.returncode} before listening on {port}")
        if listening(port):
            return
        time.sleep(0.5)
    sys.exit(f"nothing listening on {port} after {seconds}s")


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--db", default=str(BACKEND / "career_intel.db"))
    ap.add_argument("--skill", default=None, help="skill to select; default is the top-ranked one")
    args = ap.parse_args()
    db = Path(args.db).resolve()
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    row = con.execute("SELECT id FROM users WHERE email = ?", (args.email,)).fetchone()
    con.close()
    if row is None:
        sys.exit(f"no account {args.email} in {db}")

    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db.as_posix()}", "FRONTEND_ORIGIN": f"http://localhost:{WEB_PORT}"}
    token = subprocess.run(
        [PY, "-c", f"from app.core.security import create_access_token; print(create_access_token({row[0]!r}))"],
        cwd=BACKEND, env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()

    for port in (API_PORT, WEB_PORT):
        if listening(port):
            sys.exit(f"port {port} is already in use; stop whatever is listening there first")

    api = web = None
    try:
        api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", str(API_PORT)], cwd=BACKEND, env=env)
        web = subprocess.Popen([NPX, "next", "start", "--port", str(WEB_PORT)], cwd=FRONTEND,
                               env={**os.environ, "BACKEND_URL": f"http://localhost:{API_PORT}"})
        wait_for_port(API_PORT, api, "uvicorn")
        wait_for_port(WEB_PORT, web, "next start")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            context.add_cookies([{"name": "access_token", "value": token, "url": f"http://localhost:{WEB_PORT}"}])
            page = context.new_page()
            page.goto(f"http://localhost:{WEB_PORT}/skill-planner")
            page.get_by_text("If you learned one more skill, which jobs would move?").wait_for(timeout=60000)
            if args.skill:
                page.get_by_role("option", name=args.skill).first.click()
            OUT.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(OUT))
            browser.close()
        print(OUT)
    finally:
        for proc in (web, api):
            if proc is not None:
                stop(proc)


if __name__ == "__main__":
    main()
