"""Collect the proof numbers for scene 7 into video/data/proof.json.

Each part runs one of the project's own checks in the foreground and stores
the count its runner prints. Run the parts one at a time:

  C:\\Python314\\python.exe video\\skill-planner\\proof.py backend    # full pytest
  C:\\Python314\\python.exe video\\skill-planner\\proof.py frontend   # vitest
  C:\\Python314\\python.exe video\\skill-planner\\proof.py e2e        # playwright --list (Task 7 ran them all)
  C:\\Python314\\python.exe video\\skill-planner\\proof.py perf       # the 2 s budget test and its timing
  C:\\Python314\\python.exe video\\skill-planner\\proof.py git
"""
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "video" / "data" / "proof.json"
PY = str(ROOT / "backend" / "venv" / "Scripts" / "python.exe")
NPX = "npx.cmd" if sys.platform == "win32" else "npx"


def run(cmd: list[str], cwd: Path) -> str:
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = proc.stdout + proc.stderr
    if proc.returncode != 0:
        print(out[-3000:])
        sys.exit(f"{' '.join(cmd)} failed ({proc.returncode})")
    return out


def grab(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    if not match:
        print(text[-3000:])
        sys.exit(f"pattern {pattern!r} not found")
    return match.group(1)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: proof.py {backend|frontend|e2e|perf|git}")
    part = sys.argv[1]
    proof = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if part == "backend":
        out = run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"], ROOT / "backend")
        proof["backend_tests_passed"] = int(grab(r"(\d+) passed", out))
    elif part == "frontend":
        out = run([NPX, "vitest", "run"], ROOT / "frontend")
        proof["frontend_tests_passed"] = int(grab(r"Tests\s+(\d+) passed", out))
    elif part == "e2e":
        out = run([NPX, "playwright", "test", "--list"], ROOT / "frontend")
        proof["e2e_tests"] = int(grab(r"Total: (\d+) tests? in", out))
    elif part == "perf":
        out = run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-s", "tests/test_skill_gaps_perf.py"],
                  ROOT / "backend")
        proof["perf_seconds"] = float(grab(r"path\): ([\d.]+)s", out))
        # The budget and job count the narration quotes come from the test itself, never typed here.
        proof["perf_jobs"] = int(grab(r"plan\((\d+) jobs", out))
        source = (ROOT / "backend" / "tests" / "test_skill_gaps_perf.py").read_text(encoding="utf-8")
        proof["perf_budget_seconds"] = float(grab(r"assert elapsed < ([\d.]+)", source))
    elif part == "git":
        proof["commit"] = run(["git", "rev-parse", "--short", "HEAD"], ROOT).strip()
        proof["commits"] = int(run(["git", "rev-list", "--count", "HEAD"], ROOT).strip())
    else:
        sys.exit(f"unknown part {part!r}")
    proof["date"] = date.today().isoformat()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
