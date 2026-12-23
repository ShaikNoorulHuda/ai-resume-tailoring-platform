# Career Intel

A job-search workspace for one candidate: upload a resume, find and import jobs, see how well each one fits, and generate a tailored two-page resume for a specific role without inventing experience.

Runs locally. FastAPI + SQLite backend, Next.js frontend. AI features work against Anthropic, a local Ollama model, or a fully offline demo provider.

## What it does

- **Resume parsing.** PDF and Word CVs become structured profiles (experience, education, projects, skills). UK formats are handled: `PERSONAL PROFILE` headings, bracketed date ranges, glyph-less bullets from Word exports.
- **Job search and import.** Search Adzuna with filters (location, salary, remote, posted-within, experience level), or import jobs from CSV/XLSX with column mapping. Duplicates across sources collapse to one canonical job. Search history is kept and re-runnable.
- **Fit scoring.** Each job description is analysed into required and preferred skills, then matched against the profile. An ATS-style score explains what's covered and what's missing.
- **Tailored resumes.** Picks the experience, projects and bullets most relevant to the job from a master resume and fits them to two pages. Every claim must trace back to the source resume; terms it can't back are flagged rather than added. A review page shows the real PDF next to an editor for reordering, deleting and adding items back before download.
- **Applications.** Save, hide and track jobs through applied, interviewing, rejected and offer. Export matched jobs to Excel.
- **Skill planner.** Across your saved, applied and pasted jobs, ranks the skills they ask for that your resume doesn't list by how many jobs each would lift into Strong Match (70+) or Apply First (85+), shows every job's score now and with the skill, and suggests a three-skill learning order. Every number is a what-if from the same deterministic matcher, with no AI call; the page never edits your resume, and a skill you already have goes through the resume's Skill evidence editor.
- **Admin.** Users, providers (enable/disable, model settings, connection test), usage analytics and an audit log.

## Architecture

```mermaid
flowchart LR
    U["Next.js workspace<br/>resume · jobs · planner · admin"] -->|"REST + JWT"| API["FastAPI routers<br/>rate-limited · validated"]
    API --> P["Resume parser<br/>PDF and Word → profile"]
    API --> J["Job providers<br/>Adzuna · CSV/XLSX import · demo"]
    API --> M["Deterministic matcher<br/>ATS score · skill gaps"]
    API --> T["Tailoring engine<br/>select · fit two pages"]
    T --> G{"Evidence gate<br/>every claim traced to the source resume"}
    T --> L["AI provider<br/>Anthropic · Ollama · demo"]
    G --> PDF["PDF render<br/>fpdf2"]
    P --> DB[("SQLite<br/>Alembic migrations")]
    J --> DB
    M --> DB
    API --> A[("Audit log<br/>usage analytics")]
    style G fill:#0b5d63,color:#fff,stroke:#08454a
```

## Tools and technology

| Area | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic v2, SQLAlchemy, Alembic, SQLite |
| AI | Anthropic SDK, local Ollama models, an offline deterministic demo provider; QLoRA fine-tune experiment in `backend/ml` |
| Documents | pypdf and python-docx parsing, fpdf2 PDF rendering, openpyxl Excel import and export |
| Security | Argon2 password hashing, JWT auth, slowapi rate limiting, role-based admin, audit log, spreadsheet formula-injection guard |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, shadcn/Radix UI, React Hook Form + Zod, Recharts |
| Testing | pytest (1,062 tests), Vitest, Playwright end-to-end, ESLint, `tsc`, GitHub Actions workflow |

## Quick start (offline demo)

On Windows, from the repo root:

```bat
start-demo.bat
```

It creates the backend venv, writes `backend/.env` with `AI_PROVIDER=demo` and `JOB_PROVIDER=demo` (only if no `.env` exists yet), migrates, starts both servers, seeds two accounts and opens the browser:

| Account | Email | Password |
| --- | --- | --- |
| User | `demo@example.com` | `demo-password-123` |
| Admin | `demo-admin@example.com` | `demo-admin-password-123` |

These are local demo credentials only. [`DEMO_GUIDE.md`](DEMO_GUIDE.md) has a click-by-click walkthrough.

## Manual setup

Requires Python 3.11+ (developed on 3.14) and Node 24.

```bash
# Backend
cd backend
python -m venv venv
venv\Scripts\pip install -r requirements.txt     # venv/bin/pip on macOS/Linux
copy .env.example .env                           # then edit: JWT_SECRET at minimum
venv\Scripts\python -m alembic upgrade head
venv\Scripts\python -m uvicorn app.main:app --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                                      # http://localhost:3000
```

Make an existing account an admin with `backend/scripts/promote_admin.py`.

## Choosing providers

Set in `backend/.env`, then restart the backend:

| Setting | Values | Needs |
| --- | --- | --- |
| `AI_PROVIDER` | `anthropic` (default) | `ANTHROPIC_API_KEY` |
| | `ollama` | A running [Ollama](https://ollama.com) server and a pulled model (`ollama pull qwen2.5:7b`); see `OLLAMA_*` in `.env.example` |
| | `demo` | Nothing. Deterministic analysis of the real resume and job text |
| `JOB_PROVIDER` | `adzuna` (default) | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| | `demo` | Nothing. A local 30-job dataset with working filters |

Admin > Providers shows which provider is in use. An admin can disable it there, which turns that feature off until it's re-enabled, and can change the model and temperature for Anthropic and Ollama without a restart.

## Checks

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1        # pytest, tsc, eslint, vitest, next build
powershell -ExecutionPolicy Bypass -File scripts\check.ps1 -E2E   # same, with Playwright instead of the bare build
```

`backend/tests/test_skill_gaps_perf.py` holds the planner to 2 s for 100 jobs × 15 skills plus a 3-step path on this machine. It is marked `perf`; CI runs `pytest -m "not perf"`.

Playwright runs against a throwaway SQLite file and fake providers, never the real database or APIs. `.github/workflows/ci.yml` runs the same checks on GitHub Actions for every push and pull request.

## Layout

```
backend/
  app/api/           FastAPI routers (auth, resume, jobs, job descriptions, admin, ...)
  app/core/          domain logic: parsing, matching, tailoring, selection, providers
  app/services/      resume parser
  app/pdf/           resume PDF rendering
  migrations/        Alembic
  scripts/           seed_demo, promote_admin, smoke_test
  ml/                QLoRA fine-tune experiment for resume tailoring (own README)
frontend/
  src/app/           Next.js routes: (public) marketing + auth, (app) workspace, admin
  src/components/
  e2e/               Playwright specs
docs/superpowers/    design specs and implementation plans
```

`backend/ml` is a separate experiment: a Qwen2.5-1.5B LoRA adapter trained on synthetic data, evaluated against the zero-shot base model. It isn't wired into the app. See [`backend/ml/README.md`](backend/ml/README.md) and its model card.

## Limits

- Single instance. SQLite and local-disk file storage; uploads live in `backend/uploads/`.
- No hosting or HTTPS configured.
- No email delivery. Password-reset links are generated but only returned to the caller in development.
- The rate limiter keys off `X-Forwarded-For`; anything in front of the app must set that header itself.
- The skill planner scores at most the 200 most recently updated jobs per request and says so when it cuts.
