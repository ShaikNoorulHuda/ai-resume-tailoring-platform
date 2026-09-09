# Phase 4: Job Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user export the jobs currently visible on `/jobs` or `/jobs/saved` to a formatted `.xlsx` workbook — job fields plus match-score columns filled only from already-cached analysis (no new LLM calls).

**Architecture:** A pure `app/core/job_export.py` module builds the workbook with `openpyxl` (no FastAPI imports, independently testable by round-tripping through `openpyxl.load_workbook`). One new route, `POST /api/jobs/export`, added to the existing `app/api/jobs.py` — it looks up the requested jobs, computes each one's match via the already-existing `compute_job_match` only when that job's `analysis` is already cached (no `LLMProvider` dependency is even injected into the route, so a new analysis call is structurally impossible, not just avoided by convention). Frontend: one proxy route relaying binary bytes (not JSON), one shared `<ExportButton>` used from both `/jobs` and `/jobs/saved`.

**Tech Stack:** FastAPI, SQLAlchemy, `openpyxl` (new dependency, pinned `3.1.5` — already present in this environment, matches the version other pinned deps like `fpdf2` use). Next.js 16, React 19. No new frontend dependencies.

## Global Constraints

- Design doc: `docs/superpowers/specs/2026-09-09-phase4-job-export-design.md` (already approved — do not re-derive scope).
- Export never triggers a new LLM call — match/skills columns are blank unless `job.analysis` is already cached AND the caller has a resume uploaded.
- Two sheets: **Matched Jobs** always; **Search Criteria** only when the request's `search_criteria` is non-null/non-empty (only sent from `/jobs`, never from `/jobs/saved`).
- Cut from the master-prompt's column list, deliberately: no "AI Recommendation" column (no free-text generator exists anywhere in this codebase), no "Country" column (no such field on `Job`).
- Exports are ephemeral — generated in memory, streamed as the response, never persisted (no DB row, no `StorageProvider` write).
- `job_ids` in the export request: 1-200 entries.
- `POST /api/jobs/export` requires the CSRF header dependency (`require_csrf_header`) and is rate-limited `10/minute`, matching every other mutating-shaped POST in this codebase (e.g. `create_job_description`), even though it triggers no LLM call.
- Run backend tests from `backend/`: `pytest tests/path/test.py -v`. Run frontend build from `frontend/`: `npm run build`.

---

### Task 1: `app/core/job_export.py` — workbook builder

**Files:**
- Create: `backend/app/core/job_export.py`
- Create: `backend/app/schemas/job_export.py`
- Modify: `backend/requirements.txt`
- Test: `backend/tests/test_job_export.py`

**Interfaces:**
- Consumes: `Job` model (existing, all fields already exist — no schema changes).
- Produces: `build_export_workbook(jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None) -> bytes` — Task 2's route calls this. `JobExportRequest` (pydantic schema: `job_ids: list[str]`, `search_criteria: dict[str, Any] | None`) — Task 2's route uses this as its request body type.

- [ ] **Step 1: Add the dependency**

In `backend/requirements.txt`, add this line (alphabetical position doesn't matter — this file isn't sorted):

```
openpyxl==3.1.5
```

Run: `pip install openpyxl==3.1.5`
Expected: `Requirement already satisfied` (it's already present in this environment) or a normal install — either way, exit 0.

- [ ] **Step 2: Write the schema**

```python
# backend/app/schemas/job_export.py
from typing import Any

from pydantic import BaseModel, Field


class JobExportRequest(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=200)
    search_criteria: dict[str, Any] | None = None
```

- [ ] **Step 3: Write the failing tests**

```python
# backend/tests/test_job_export.py
from datetime import datetime
from io import BytesIO

from openpyxl import load_workbook

from app.core.job_export import build_export_workbook
from app.models.job import Job

_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Job URL", "Match Score", "Skills Match %", "Experience Match %", "Education Match %",
    "Technology Match %", "Matching Skills", "Missing Skills", "Full Job Description",
    "Job Requirements", "Last Seen Date",
]

_MATCH_RESULT = {
    "overall_score": 82,
    "categories": {"skills": 90, "experience": 80, "education": 100, "technology": 70},
    "requirements": [
        {"text": "Python", "category": "skills", "status": "strong"},
        {"text": "Kubernetes", "category": "technology", "status": "missing"},
    ],
}


def _job(job_id="job-1", **overrides):
    defaults = dict(
        id=job_id, source="adzuna", external_id=job_id, title="Senior Engineer", company="Acme",
        location="London", salary_min=50000.0, salary_max=70000.0, currency="GBP",
        employment_type="full_time", remote_type="remote", experience_level="senior",
        description="Build things with Python.", requirements=["3+ years Python"], skills=["Python"],
        url="https://example.com/1",
    )
    defaults.update(overrides)
    return Job(**defaults)


def test_matched_jobs_sheet_is_the_only_sheet_when_no_search_criteria():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    assert wb.sheetnames == ["Matched Jobs"]


def test_search_criteria_sheet_added_when_criteria_present():
    content = build_export_workbook([_job()], {"job-1": None}, {"keywords": "Data Scientist"})
    wb = load_workbook(BytesIO(content))
    assert wb.sheetnames == ["Matched Jobs", "Search Criteria"]


def test_matched_jobs_header_row_matches_spec_order():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert [c.value for c in ws[1]] == _MATCHED_JOBS_HEADERS


def test_job_row_values_without_match_result():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert row[0] == "Senior Engineer"
    assert row[1] == "Acme"
    assert row[5] == "GBP"
    assert row[12] is None  # Match Score blank when uncached
    assert row[17] == ""  # Matching Skills blank
    assert row[18] == ""  # Missing Skills blank


def test_job_row_values_with_match_result():
    content = build_export_workbook([_job()], {"job-1": _MATCH_RESULT}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert row[12] == 82  # Match Score
    assert row[13] == 90  # Skills Match %
    assert row[14] == 80  # Experience Match %
    assert row[15] == 100  # Education Match %
    assert row[16] == 70  # Technology Match %
    assert row[17] == "Python"  # Matching Skills (strong/weak)
    assert row[18] == "Kubernetes"  # Missing Skills


def test_frozen_panes_and_autofilter_cover_full_range():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:V2"


def test_date_columns_are_real_dates_not_strings():
    content = build_export_workbook(
        [_job(posted_at=datetime(2026, 9, 1), last_seen_at=datetime(2026, 9, 5))], {"job-1": None}, None
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    posted_cell = ws.cell(row=2, column=10)
    last_seen_cell = ws.cell(row=2, column=22)
    assert isinstance(posted_cell.value, datetime)
    assert isinstance(last_seen_cell.value, datetime)


def test_search_criteria_sheet_omits_empty_fields_and_labels_correctly():
    content = build_export_workbook(
        [_job()], {"job-1": None},
        {"keywords": "Data Scientist", "location": "", "job_type": ["full_time", ""], "country": "gb"},
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Search Criteria"]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    assert rows == [["Keywords", "Data Scientist"], ["Country", "gb"], ["Job Type", "full_time"]]


def test_multiple_jobs_produce_multiple_rows():
    content = build_export_workbook([_job("job-1"), _job("job-2", title="Data Scientist")], {}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert ws.max_row == 3  # header + 2 jobs
    assert ws.cell(row=3, column=1).value == "Data Scientist"
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `pytest tests/test_job_export.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.job_export'`

- [ ] **Step 5: Write the implementation**

```python
# backend/app/core/job_export.py
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.models.job import Job

_MAX_COLUMN_WIDTH = 60

_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Job URL", "Match Score", "Skills Match %", "Experience Match %", "Education Match %",
    "Technology Match %", "Matching Skills", "Missing Skills", "Full Job Description",
    "Job Requirements", "Last Seen Date",
]

_WRAP_COLUMNS = {"Matching Skills", "Missing Skills", "Full Job Description", "Job Requirements"}
_DATE_COLUMNS = {"Posted Date", "Last Seen Date"}

# Order here is the row order in the Search Criteria sheet — matches the
# fields frontend's JobFilterState (src/lib/jobFilters.ts) actually holds.
_SEARCH_CRITERIA_LABELS = {
    "keywords": "Keywords",
    "location": "Location",
    "country": "Country",
    "salary_min": "Min Salary",
    "salary_max": "Max Salary",
    "job_type": "Job Type",
    "posted_within_days": "Posted Within (days)",
}


def _requirement_texts(match_result: dict | None, statuses: tuple[str, ...]) -> str:
    if match_result is None:
        return ""
    texts = [r["text"] for r in match_result["requirements"] if r["status"] in statuses]
    return ", ".join(texts)


def _job_row(job: Job, match_result: dict | None) -> list:
    categories = match_result["categories"] if match_result else {}
    return [
        job.title, job.company, job.location, job.salary_min, job.salary_max, job.currency,
        job.employment_type, job.remote_type, job.experience_level, job.posted_at, job.source,
        job.url,
        match_result["overall_score"] if match_result else None,
        categories.get("skills"), categories.get("experience"), categories.get("education"),
        categories.get("technology"),
        _requirement_texts(match_result, ("strong", "weak")),
        _requirement_texts(match_result, ("missing",)),
        job.description,
        "; ".join(job.requirements),
        job.last_seen_at,
    ]


def _autosize_and_style(ws: Worksheet, headers: list[str]) -> None:
    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(headers))
    ws.auto_filter.ref = f"A1:{last_col_letter}{ws.max_row}"

    for cell in ws[1]:
        cell.font = Font(bold=True)

    for col_index, header in enumerate(headers, start=1):
        col_letter = get_column_letter(col_index)
        max_len = len(header)
        for row in ws.iter_rows(min_col=col_index, max_col=col_index, min_row=2):
            value = row[0].value
            if value is not None:
                max_len = max(max_len, len(str(value)))
            if header in _WRAP_COLUMNS:
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[col_letter].width = min(max_len + 2, _MAX_COLUMN_WIDTH)


def _write_matched_jobs_sheet(ws: Worksheet, jobs: list[Job], match_results: dict[str, dict | None]) -> None:
    ws.title = "Matched Jobs"
    ws.append(_MATCHED_JOBS_HEADERS)
    for job in jobs:
        ws.append(_job_row(job, match_results.get(job.id)))

    for header_index, header in enumerate(_MATCHED_JOBS_HEADERS, start=1):
        if header not in _DATE_COLUMNS:
            continue
        for row in ws.iter_rows(min_col=header_index, max_col=header_index, min_row=2):
            if row[0].value is not None:
                row[0].number_format = "yyyy-mm-dd"

    _autosize_and_style(ws, _MATCHED_JOBS_HEADERS)


def _write_search_criteria_sheet(ws: Worksheet, search_criteria: dict) -> None:
    ws.title = "Search Criteria"
    headers = ["Filter", "Value"]
    ws.append(headers)
    for key, label in _SEARCH_CRITERIA_LABELS.items():
        value = search_criteria.get(key)
        if isinstance(value, list):
            value = ", ".join(v for v in value if v)
        if not value:
            continue
        ws.append([label, value])
    _autosize_and_style(ws, headers)


def build_export_workbook(
    jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None
) -> bytes:
    """Builds the export workbook and returns its raw .xlsx bytes.
    `match_results` maps job.id -> a compute_job_match() result, or None
    for a job whose analysis isn't cached (or the caller has no resume) —
    that job's match/skills columns are left blank, never re-computed via
    a new LLM call here. `search_criteria` (the frontend's JobFilterState,
    as a plain dict) adds a second "Search Criteria" sheet only when
    truthy — omitted entirely for a saved-jobs export."""
    wb = Workbook()
    matched_ws = wb.active
    _write_matched_jobs_sheet(matched_ws, jobs, match_results)

    if search_criteria:
        criteria_ws = wb.create_sheet()
        _write_search_criteria_sheet(criteria_ws, search_criteria)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_job_export.py -v`
Expected: PASS (all 9 tests)

- [ ] **Step 7: Commit**

```bash
git add backend/requirements.txt backend/app/schemas/job_export.py backend/app/core/job_export.py backend/tests/test_job_export.py
git commit -m "feat(backend): job_export workbook builder (Matched Jobs + Search Criteria sheets)"
```

---

### Task 2: `POST /api/jobs/export` route

**Files:**
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_jobs_export_route.py`

**Interfaces:**
- Consumes: `build_export_workbook` and `JobExportRequest` (Task 1), `compute_job_match` and `_user_profile_dict` (already in `jobs.py` from Phase 3).
- Produces: `POST /api/jobs/export` — Task 3's frontend proxy calls this by path.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_jobs_export_route.py
from io import BytesIO
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api.jobs import router as jobs_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}

EMPTY_ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}


def _job(source="adzuna", external_id="1", **overrides):
    defaults = dict(
        source=source, external_id=external_id, title="Engineer", company="Acme", location="London",
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{source}/{external_id}",
    )
    defaults.update(overrides)
    return Job(**defaults)


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)

    user = User(id=str(uuid.uuid4()), email="export@example.com", password_hash="x", full_name="E", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_export_returns_a_valid_workbook(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "attachment" in resp.headers["content-disposition"]
    wb = load_workbook(BytesIO(resp.content))
    assert wb.sheetnames == ["Matched Jobs"]


def test_export_with_search_criteria_adds_second_sheet(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export",
        json={"job_ids": [job.id], "search_criteria": {"keywords": "Data Scientist"}},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb.sheetnames == ["Matched Jobs", "Search Criteria"]


def test_export_fills_match_columns_when_analysis_cached_and_resume_present(app_client):
    client, user, db_session = app_client
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job(analysis=EMPTY_ANALYSIS)
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is not None  # Match Score populated


def test_export_leaves_match_columns_blank_when_analysis_not_cached(app_client):
    client, user, db_session = app_client
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()  # analysis is None
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is None


def test_export_leaves_match_columns_blank_when_no_resume(app_client):
    client, user, db_session = app_client
    job = _job(analysis=EMPTY_ANALYSIS)
    db_session.add(job)
    db_session.commit()
    assert user.resume is None

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is None


def test_export_silently_skips_nonexistent_job_ids(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export", json={"job_ids": [job.id, str(uuid.uuid4())]}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb["Matched Jobs"].max_row == 2  # header + the one real job


def test_export_400s_when_every_id_is_nonexistent(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/export", json={"job_ids": [str(uuid.uuid4())]}, headers=CSRF_HEADERS)
    assert resp.status_code == 400


def test_export_requires_csrf_header(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]})
    assert resp.status_code == 403


def test_export_requires_authentication(app_client):
    client, user, db_session = app_client
    client.cookies.clear()
    resp = client.post("/api/jobs/export", json={"job_ids": ["x"]}, headers=CSRF_HEADERS)
    assert resp.status_code == 401


def test_export_rejects_empty_job_ids(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/export", json={"job_ids": []}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_export_rejects_too_many_job_ids(app_client):
    client, user, db_session = app_client
    resp = client.post(
        "/api/jobs/export", json={"job_ids": [str(uuid.uuid4()) for _ in range(201)]}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 422
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs_export_route.py -v`
Expected: FAIL — 404 (route doesn't exist yet) on every test.

- [ ] **Step 3: Add the route**

In `backend/app/api/jobs.py`, change the import lines. First:

```python
from app.core.deps import get_current_user
```
becomes:
```python
from app.core.deps import get_current_user, require_csrf_header
```

Add two new imports (alphabetical position among the existing `from app.core...` block):
```python
from app.core.job_export import build_export_workbook
```
and, near the top with the other `fastapi` imports, add `Response`:
```python
from fastapi.responses import Response
```

Add the schema import:
```python
from app.schemas.job_export import JobExportRequest
```

Then add this route at the end of the file (after `match_job`):

```python
@router.post("/export", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def export_jobs(
    request: Request,
    payload: JobExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jobs = [job for job in (db.get(Job, job_id) for job_id in payload.job_ids) if job is not None]
    if not jobs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="None of the requested jobs were found")

    resume = current_user.resume
    match_results: dict[str, dict | None] = {}
    for job in jobs:
        if job.analysis is not None and resume is not None:
            match_results[job.id] = compute_job_match(
                resume.structured_profile or {}, _user_profile_dict(current_user.profile), job, job.analysis
            )
        else:
            match_results[job.id] = None

    content = build_export_workbook(jobs, match_results, payload.search_criteria)

    filename = f"jobs-export-{utcnow().strftime('%Y-%m-%d')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
```

Note this route deliberately does NOT take `llm: LLMProvider = Depends(get_llm_provider)` — no LLM dependency is injected at all, so a new analysis call is structurally impossible here, not just avoided by convention.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jobs_export_route.py -v`
Expected: PASS (all 11 tests)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v`
Expected: PASS (no regressions)

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/jobs.py backend/tests/test_jobs_export_route.py
git commit -m "feat(backend): POST /api/jobs/export route"
```

---

### Task 3: Frontend — export proxy route + `<ExportButton>`

**Files:**
- Create: `frontend/src/app/api/jobs/export/route.ts`
- Create: `frontend/src/components/jobs/ExportButton.tsx`

**Interfaces:**
- Consumes: `backendFetch` (existing, `@/lib/api`), `JobFilterState` (existing, `@/lib/jobFilters`), `Button` (existing, `@/components/ui/button`).
- Produces: `<ExportButton jobIds searchCriteria? />` — Task 4 wires this into both pages.

- [ ] **Step 1: Write the proxy route**

```typescript
// frontend/src/app/api/jobs/export/route.ts
import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

/**
 * Not proxyToBackend — that helper always sets Content-Type:
 * application/json on the relayed response, which would corrupt the
 * binary .xlsx bytes. This forwards the JSON request body (via
 * backendFetch's own body-serialization) but relays the response as raw
 * bytes, mirroring resume-versions/[id]/pdf/route.ts's existing pattern.
 */
export async function POST(request: NextRequest) {
  const body = await request.json();
  const backendRes = await backendFetch("/api/jobs/export", { method: "POST", body, csrf: true });

  if (!backendRes.ok) {
    const errorBody = await backendRes.text();
    return new NextResponse(errorBody, {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const arrayBuffer = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(arrayBuffer, { status: backendRes.status });
  const contentType = backendRes.headers.get("content-type");
  const contentDisposition = backendRes.headers.get("content-disposition");
  if (contentType) nextRes.headers.set("Content-Type", contentType);
  if (contentDisposition) nextRes.headers.set("Content-Disposition", contentDisposition);
  return nextRes;
}
```

- [ ] **Step 2: Write `<ExportButton>`**

```tsx
// frontend/src/components/jobs/ExportButton.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobFilterState } from "@/lib/jobFilters";

/**
 * Shared export trigger for both /jobs and /jobs/saved. `searchCriteria`
 * is omitted (not sent as null) when the caller has no active search —
 * the /jobs/saved page never passes it, so the backend never adds a
 * Search Criteria sheet for that export.
 */
export function ExportButton({ jobIds, searchCriteria }: { jobIds: string[]; searchCriteria?: JobFilterState }) {
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    setExporting(true);
    setError(null);
    try {
      const res = await fetch("/api/jobs/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: jobIds, search_criteria: searchCriteria ?? null }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't generate the export");
        return;
      }
      const blob = await res.blob();
      const disposition = res.headers.get("Content-Disposition");
      const match = disposition?.match(/filename="([^"]+)"/);
      const filename = match?.[1] ?? "jobs-export.xlsx";

      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <Button variant="outline" size="sm" onClick={handleExport} disabled={exporting || jobIds.length === 0}>
        {exporting ? "Exporting..." : "Export to Excel"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
```

- [ ] **Step 3: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean. (No callers yet — this just confirms both files type-check.)

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/api/jobs/export/route.ts frontend/src/components/jobs/ExportButton.tsx
git commit -m "feat(frontend): export proxy route + ExportButton"
```

---

### Task 4: Wire `<ExportButton>` into `/jobs` and `/jobs/saved`

**Files:**
- Modify: `frontend/src/components/jobs/JobDashboardResults.tsx`
- Modify: `frontend/src/app/(app)/jobs/page.tsx`
- Modify: `frontend/src/components/jobs/SavedJobsList.tsx`

**Interfaces:**
- Consumes: `ExportButton` (Task 3), `JobFilterState` (existing).
- Produces: nothing new for later tasks — this is the last task in the plan.

- [ ] **Step 1: Give `JobDashboardResults` a `filters` prop and render the button**

Replace the entire contents of `frontend/src/components/jobs/JobDashboardResults.tsx` with:

```tsx
"use client";

import { useMemo, useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobFilterState } from "@/lib/jobFilters";
import type { JobState, JobSummary } from "@/lib/types";

const REMOTE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "all", label: "All" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "on_site", label: "On-site" },
];

/**
 * Owns two independent pieces of client state on top of the server-fetched
 * page: the remote-type filter (client-side only, applied to the
 * already-fetched jobs, per the design doc — no re-fetch) and the job list
 * itself (mutated locally when a card is hidden, so it disappears from
 * view without a full page reload; the exclusion also happens server-side
 * on the *next* real search).
 */
export function JobDashboardResults({ initialJobs, filters }: { initialJobs: JobSummary[]; filters: JobFilterState }) {
  const [jobs, setJobs] = useState(initialJobs);
  const [remoteFilter, setRemoteFilter] = useState("all");

  const visible = useMemo(
    () => (remoteFilter === "all" ? jobs : jobs.filter((job) => job.remote_type === remoteFilter)),
    [jobs, remoteFilter]
  );

  function handleStateChange(jobId: string, next: JobState) {
    if (next === "hidden") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted-foreground">Remote:</span>
          {REMOTE_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setRemoteFilter(option.value)}
              className={`rounded-full border px-3 py-1 text-xs transition-colors ${
                remoteFilter === option.value
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border/60 text-muted-foreground hover:bg-muted"
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
        <ExportButton jobIds={visible.map((job) => job.id)} searchCriteria={filters} />
      </div>

      {visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No jobs matched your current filters. Try expanding your location or salary range.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {visible.map((job) => (
            <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
          ))}
        </div>
      )}
    </div>
  );
}
```

Export uses `visible` (the remote-type-filtered list), not the unfiltered `jobs` — matches the design's "export what's on screen."

- [ ] **Step 2: Pass `filters` from the page**

In `frontend/src/app/(app)/jobs/page.tsx`, change the `JobDashboardResults` usage:

```tsx
<JobDashboardResults key={qs} initialJobs={jobs} filters={filters} />
```

(`filters` is already computed on the line above via `parseJobFilters(sp)` — no new variable needed.)

- [ ] **Step 3: Render the button on the saved-jobs list**

Replace the entire contents of `frontend/src/components/jobs/SavedJobsList.tsx` with (no `searchCriteria` prop passed to `ExportButton` — a saved list isn't the result of one search):

```tsx
"use client";

import { useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobState, JobSummary } from "@/lib/types";

export function SavedJobsList({ initialJobs }: { initialJobs: JobSummary[] }) {
  const [jobs, setJobs] = useState(initialJobs);

  function handleStateChange(jobId: string, next: JobState) {
    // Every card here started "saved" — anything other than staying
    // "saved" (hiding it, or un-saving it back to neutral) means it no
    // longer belongs on this list.
    if (next !== "saved") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  if (jobs.length === 0) {
    return <p className="text-sm text-muted-foreground">Save jobs here so you can come back to them later.</p>;
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex justify-end">
        <ExportButton jobIds={jobs.map((job) => job.id)} />
      </div>
      <div className="flex flex-col gap-3">
        {jobs.map((job) => (
          <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/jobs/JobDashboardResults.tsx "frontend/src/app/(app)/jobs/page.tsx" frontend/src/components/jobs/SavedJobsList.tsx
git commit -m "feat(frontend): wire ExportButton into /jobs and /jobs/saved"
```

---

## Manual end-to-end verification (after all tasks land)

Not a task with its own commit — a final sanity pass:

1. Start backend + frontend together, log in with a resume already uploaded.
2. On `/jobs`, run a search, click "Export to Excel". Confirm a `.xlsx` downloads, opens in Excel/LibreOffice with a frozen header row, a filter dropdown on each column, and a "Search Criteria" sheet reflecting the search you ran.
3. View one job's detail page (triggers its match analysis to be cached), go back to `/jobs`, export again — confirm that job's row now has Match Score/Skills Match filled in, while other still-unanalyzed jobs' rows stay blank in those columns.
4. Save a couple of jobs, go to `/jobs/saved`, click "Export to Excel" — confirm it downloads with only one sheet (no "Search Criteria").
5. Confirm the Export button is disabled (or hidden) when a results/saved list is empty.
