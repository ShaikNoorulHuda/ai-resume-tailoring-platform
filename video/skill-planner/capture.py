"""Capture a real GET /api/skill-gaps response for the Transit Map video.

Runs the real FastAPI app in-process (TestClient) and saves the response's
`data`, plus where it came from, to video/data/skill_gaps.json.

  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --list
  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL
  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL --demo-jobs

Default: read-only against backend/career_intel.db -- it mints an access
token for the account (no login) and makes the one GET request.
--demo-jobs (for an account with too few analysed jobs, which the spec
allows): copies only that account's resume and job preferences into a
throwaway database (video/data/capture-demo.db), with the TRIMMED_SKILLS taken
off the copy's skill lists (experience and project text unchanged), saves and
analyses the app's own demo job listings there with the demo providers, then
makes the same GET. The real database is opened read-only in that mode.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
REAL_DB = BACKEND / "career_intel.db"
OUT_DIR = ROOT / "video" / "data"
DEMO_DB = OUT_DIR / "capture-demo.db"
DEMO_QUERIES = ["data", "machine learning", "engineer", "analyst"]
MIN_JOBS = 8
# Demo path only. The demo resume already covers every skill the 30 demo jobs
# ask for, so all 30 score 70+ and no skill can lift a job into Strong Match.
# To give the planner something to show, these named skills are taken off the
# throwaway copy of the resume's skill lists (skill lists, key_skills and skill
# evidence only -- no text is edited, nothing is added; the prose still mentions
# them, so the matcher still counts them as owned). The real database and the
# real resume are never touched, and skill_gaps.json records what was removed.
TRIMMED_SKILLS = ("SQL", "Apache Airflow", "Apache Spark", "Terraform")
CSRF = {"X-Requested-With": "career-intel-frontend"}

LIST_SQL = """
SELECT u.email,
  (SELECT COUNT(*) FROM resumes r WHERE r.user_id = u.id
     AND r.structured_profile IS NOT NULL AND r.structured_profile != 'null'),
  (SELECT COUNT(*) FROM job_states s JOIN jobs j ON j.id = s.job_id WHERE s.user_id = u.id
     AND (s.state = 'saved' OR s.application_status IS NOT NULL)
     AND j.analysis IS NOT NULL AND j.analysis != 'null'),
  (SELECT COUNT(*) FROM job_descriptions d WHERE d.user_id = u.id
     AND d.analysis IS NOT NULL AND d.analysis != 'null')
FROM users u ORDER BY u.email
"""


def read_only(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def list_accounts() -> None:
    con = read_only(REAL_DB)
    for email, resume, tracked, jds in con.execute(LIST_SQL):
        print(f"{email:40} resume={resume} saved/applied analysed={tracked} job descriptions analysed={jds}")
    con.close()


def load_app(db: Path, demo: bool):
    os.environ["DATABASE_URL"] = f"sqlite:///{db.as_posix()}"
    if demo:
        os.environ["JOB_PROVIDER"] = "demo"
        os.environ["AI_PROVIDER"] = "demo"
    os.chdir(BACKEND)  # backend/.env (JWT_SECRET) is read from the working directory
    sys.path.insert(0, str(BACKEND))
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def token_for(email: str) -> str:
    from sqlalchemy import select

    from app.core.security import create_access_token
    from app.database import SessionLocal
    from app.models.user import User

    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.email == email)).first()
        if user is None:
            sys.exit(f"no account {email}")
        return create_access_token(user.id)



def trim_profile(profile: dict) -> tuple[dict, dict[str, list[str]]]:
    """Take TRIMMED_SKILLS (exact, case-insensitive item names) off a profile copy's
    skill lists, key_skills and skill_evidence. Experience, project and summary text
    is not touched. Returns (profile, removed) where removed maps each TRIMMED_SKILLS
    name to the places it was actually removed from, e.g. {"SQL": ["skills.programming"]}.
    """
    wanted = {name.lower(): name for name in TRIMMED_SKILLS}
    removed: dict[str, list[str]] = {}

    def keep(items: list[str], where: str) -> list[str]:
        kept = []
        for item in items:
            name = wanted.get(item.strip().lower())
            if name is None:
                kept.append(item)
            else:
                removed.setdefault(name, []).append(where)
        return kept

    profile["skills"] = {group: keep(items, f"skills.{group}") for group, items in (profile.get("skills") or {}).items()}
    if profile.get("key_skills"):
        profile["key_skills"] = keep(profile["key_skills"], "key_skills")
    for key, entry in (profile.get("skill_evidence") or {}).items():
        entry["skills"] = keep(entry.get("skills") or [], f"skill_evidence.{key}")
    return profile, removed


def seed_demo_account(email: str) -> dict[str, list[str]]:
    """Throwaway DB only: a copy of the account's resume with TRIMMED_SKILLS taken
    off its skill lists (see trim_profile), plus its job preferences. Returns what
    was actually removed. Exits non-zero if a TRIMMED_SKILLS name was not found."""
    con = read_only(REAL_DB)
    row = con.execute(
        "SELECT u.id, r.structured_profile FROM users u JOIN resumes r ON r.user_id = u.id WHERE u.email = ?",
        (email,),
    ).fetchone()
    if row is None or row[1] in (None, "null"):
        sys.exit(f"{email} has no structured resume")
    prefs = con.execute(
        "SELECT remote_preference, preferred_cities, preferred_countries, salary_min, salary_currency "
        "FROM user_profiles WHERE user_id = ?",
        (row[0],),
    ).fetchone()
    con.close()

    profile, removed = trim_profile(json.loads(row[1]))
    missing = [name for name in TRIMMED_SKILLS if name not in removed]
    if missing:
        sys.exit(f"TRIMMED_SKILLS not found in {email}'s skill lists: {missing}")

    import app.models  # noqa: F401  (registers every table)
    from app.database import Base, SessionLocal, engine
    from app.models.profile import UserProfile
    from app.models.resume import Resume
    from app.models.user import User, UserRole

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        user = User(id=str(uuid.uuid4()), email=email, password_hash="capture-only", full_name="Capture",
                    role=UserRole.USER)
        db.add(user)
        db.flush()
        db.add(Resume(user_id=user.id, original_filename="resume", storage_path="capture-only", file_type="pdf",
                      file_size_bytes=0, structured_profile=profile))
        if prefs is not None:
            db.add(UserProfile(user_id=user.id, remote_preference=prefs[0],
                               preferred_cities=json.loads(prefs[1] or "[]"),
                               preferred_countries=json.loads(prefs[2] or "[]"),
                               salary_min=prefs[3], salary_currency=prefs[4]))
        db.commit()
    return removed


def save_and_analyse_demo_jobs(client) -> int:
    from app.core.rate_limit import limiter

    limiter.enabled = False  # one match call per job in a row; throwaway database only
    ids: list[str] = []
    for query in DEMO_QUERIES:
        resp = client.get("/api/jobs/search", params={"keywords": query, "results_per_page": 50})
        resp.raise_for_status()
        for job in resp.json()["data"]["jobs"]:
            if job["id"] not in ids:
                ids.append(job["id"])
    for job_id in ids:
        client.put(f"/api/jobs/{job_id}/state", json={"state": "saved"}, headers=CSRF).raise_for_status()
        client.get(f"/api/jobs/{job_id}/match").raise_for_status()
    limiter.enabled = True
    return len(ids)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="accounts in the real DB with their analysed-job counts")
    ap.add_argument("--email")
    ap.add_argument("--demo-jobs", action="store_true")
    args = ap.parse_args()
    if args.list:
        list_accounts()
        return
    if not args.email:
        ap.error("--email is required")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.demo_jobs:
        DEMO_DB.unlink(missing_ok=True)
        client = load_app(DEMO_DB, demo=True)
        removed = seed_demo_account(args.email)
        client.cookies.set("access_token", token_for(args.email))
        print(f"saved and analysed {save_and_analyse_demo_jobs(client)} demo jobs in {DEMO_DB}")
    else:
        client = load_app(REAL_DB, demo=False)
        client.cookies.set("access_token", token_for(args.email))

    start = time.perf_counter()
    resp = client.get("/api/skill-gaps")
    planner_ms = round((time.perf_counter() - start) * 1000)
    if resp.status_code != 200:
        sys.exit(f"GET /api/skill-gaps -> {resp.status_code}: {resp.text[:300]}")
    data = resp.json()["data"]
    if not args.demo_jobs and data["jobs_considered"] < MIN_JOBS:
        print(f"only {data['jobs_considered']} analysed jobs in scope (< {MIN_JOBS}); rerun with --demo-jobs")
        sys.exit(2)

    record = {
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": ("demo job listings scored against the demo resume, trimmed" if args.demo_jobs
                   else "the account's own saved, applied and pasted jobs"),
        "demo_jobs": args.demo_jobs,
        "resume": (f"demo resume with {', '.join(removed)} taken off its skill lists "
                   "(experience and project text unchanged)" if args.demo_jobs
                   else "the account's real resume"),
        "trimmed_skills": list(removed) if args.demo_jobs else [],
        "trimmed_from": removed if args.demo_jobs else {},
        "planner_ms": planner_ms,
        "response": data,
    }
    (OUT_DIR / "skill_gaps.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"jobs_considered={data['jobs_considered']} skills={len(data['skills'])} "
          f"path={[stop['skill'] for stop in data['path']]} planner_ms={planner_ms}")
    for skill in data["skills"][:3]:
        print(f"  {skill['skill']}: asking={skill['jobs_asking']} to_strong={skill['jobs_to_strong']} "
              f"avg_gain={skill['avg_gain']}")
    # Scenes 3 and 4 need a skill that lifts a job into Strong Match and a path stop that does.
    problems = []
    if not any(skill["jobs_to_strong"] >= 1 for skill in data["skills"]):
        problems.append("no skill has jobs_to_strong >= 1")
    if not any(stop["new_strong"] >= 1 for stop in data["path"]):
        problems.append("no path stop has new_strong >= 1")
    if problems:
        print(f"WARNING: {'; '.join(problems)}; the video scenes 3 and 4 cannot use this capture", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
