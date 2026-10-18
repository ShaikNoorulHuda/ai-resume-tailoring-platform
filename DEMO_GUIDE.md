# Local Demo Guide

A 5-10 minute walkthrough of the AI Career Intelligence platform running **entirely offline** on this laptop — no API keys, no internet-dependent AI/job calls, no hosting.

## Before you start

1. Double-click `start-demo.bat` (or run it from a terminal in the project root).
2. Wait for the browser to open automatically at `http://localhost:3000`. The script waits for both services to report healthy before opening it — if it doesn't open within a minute or two, check the two console windows it opened (backend and frontend) for errors.
3. You'll see a thin amber **DEMO MODE** strip at the top of every page once logged in — confirms `AI: Local Demo` and `Jobs: Local Demo` are active. If you don't see it, the app is running against real providers instead (check `backend/.env`).

**Demo credentials** (created automatically by the launcher, safe to reuse — not real secrets):
- User: `demo@example.com` / `demo-password-123`
- Admin: `demo-admin@example.com` / `demo-admin-password-123`

You can also register a brand-new account live during the demo instead — either works.

---

## The walkthrough (exactly what to click)

### 1. Login
Go to `http://localhost:3000/login`, sign in with the demo user (or register live).

### 2. Upload a resume
Navigate to **My Resume**. Drag in any real `.pdf`/`.docx`/`.txt` resume (or use `frontend/e2e/fixtures/resume.txt` for a quick, guaranteed-clean run). Point out that parsing is instant and fully local — no AI call needed for this step at all.

### 3. Paste a job description
Go to **Job Descriptions** → **New**. Paste in any real JD text (a real posting works great — pull one from LinkedIn/Indeed and paste the text). Save it.

### 4. Show JD requirements
Click into the saved JD, click **Analyze**. This is the first place the Local Demo AI provider runs — point out it's reading the *actual pasted text*, not a canned response: paste a different JD and re-analyze to show the extracted skills/requirements genuinely change.

### 5. Show candidate match
Click **Analyze Match** on the same JD page. Walk through the category breakdown (skills, experience, education, technology, keywords, responsibilities, ATS compatibility) — this score is fully deterministic, computed the same way regardless of demo/real mode.

### 6. Open the ATS Checker
Navigate to **My Resume** → **ATS Score** (or the ATS tab on the JD page). Show the score and the specific issues flagged.

### 7. Show highlighted JD / missing requirements
On the match or ATS view, point out matched vs. missing requirements — evidence-based, tied to the actual resume text.

### 8. Tailor the resume
Click **Tailor Resume**. Explain what's happening: the Local Demo AI reorders your real experience/project entries by relevance to *this specific JD* — genuinely different JDs produce genuinely different orderings — but it never invents a company, title, date, or skill that isn't already on your resume.

### 9. Point out TruthGuard
Mention (or open dev tools/network tab briefly if you want to go deeper) that every tailored result passes a fabrication check before it's ever shown — if the AI provider had invented anything not traceable back to the original resume, this step would reject it outright.

### 10. Generate & download PDF
Click **Download PDF** on the tailored version. Open the downloaded file — real, readable PDF with the candidate's real (reordered/prioritized) content.

### 11. Open Jobs
Navigate to **Find Jobs**. You're now searching the 30-job local demo dataset (AI Engineer, ML Engineer, Data Scientist, Data Engineer, Analytics Engineer, BI Analyst, Data Analyst, Software Engineer, NLP Engineer, Computer Vision Engineer, MLOps Engineer — varied companies, locations, salaries, currencies, remote/hybrid/on-site).

### 12. Filter jobs
Try a keyword (`Data Engineer`), a location (`London`), a salary floor, and the Remote filter — show the result count genuinely changing each time, and that combining filters narrows further. This is a real backend query, not a client-side filter.

### 13. Match/ATS/tailor an actual job listing
Open one of the search results, run **Analyze Match** and **ATS**, then **Tailor** for it too — same pipeline as the JD flow above, proving imported and native/demo jobs behave identically.

### 14. Import an Excel/CSV file
Navigate to **Import Jobs**. Upload a small spreadsheet (any `.xlsx`/`.csv` with Company/Title/Description-ish columns — or build one on the spot in Excel). Walk through: preview → column mapping → confirm → the batch detail page.

### 15. Show deduplication
If you import the same file twice, point out the second import doesn't create duplicate rows for identical entries.

### 16. Match the imported job
From the batch detail page, run **Analyze All**, then open one job and match/ATS/tailor it exactly like a demo-provider job — same canonical pipeline underneath, no separate code path.

### 17. Export to Excel
From the jobs dashboard, select some jobs (native/demo and/or imported) and **Export to Excel**. Open the downloaded file and show the Matched Jobs / Search Criteria / Summary sheets.

### 18. Plan the next skill
Save two or three jobs from **Find Jobs** and open each one once (that analyses it), then open **Skill Planner** in the sidebar. Pick a skill in the list: the table shows each job's score now and what it would be if the resume listed that skill, and the strip above shows a three-skill order. Point out that the page never edits the resume. **I already have this** goes to the resume's Skill evidence editor, where the user confirms where they used it.

### 19. Admin dashboard
Log out, log back in as `demo-admin@example.com`. Open **Admin** → walk through **Users**, **Providers** (point out it shows `demo` as the active provider, never a fake credential), **AI Configuration**, and **Audit Log**.

---

## If something doesn't work mid-demo

- **A page hangs on "Analyzing..."/"Tailoring..."/"Importing..."**: check the backend console window for a stack trace — every workflow has a bounded timeout and should surface a clear error, not hang forever.
- **DEMO MODE banner is missing**: `backend/.env` doesn't have `AI_PROVIDER=demo`/`JOB_PROVIDER=demo` set — add both lines and restart the backend window.
- **Ports already in use**: another instance is probably already running — close the existing backend/frontend windows first.

## Switching to real providers later

Nothing about demo mode is destructive or one-way. To use real Anthropic/Adzuna instead of the local demo providers, edit `backend/.env`:

```
AI_PROVIDER=anthropic
JOB_PROVIDER=adzuna
ANTHROPIC_API_KEY=<your real key>
ADZUNA_APP_ID=<your real id>
ADZUNA_APP_KEY=<your real key>
```

Restart the backend. The DEMO MODE banner disappears automatically (it only renders when either provider is set to `demo`), and every route behaves exactly as it does today — nothing about the demo work changed or replaced the real provider code paths.
