# Phase 5 Spec 4: Admin Observability — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add three read-only admin views — Overview (dashboard metrics), Analytics (9 interactive charts), and Audit Logs (filterable paginated table) — over data Specs 1-3 already write, plus one small instrumentation addition (job-search location tracking) those views need.

**Architecture:** One new backend router (`app/api/admin_analytics.py`) with 3 GET routes, backed by a shared query-helper module (`app/core/admin_analytics.py`) for time-bucketing and JSON-meta aggregation. Three new admin pages, each a server component fetching via `serverGet` and re-rendering on a URL-state filter change (same `router.push` + `key={qs}` remount pattern as `AdminUserFilters`/`AdminUsersTable`). Charts use `recharts` (new dependency), sequential-blue by default with a status-red line for the error-rate chart, per the `dataviz` skill's validated reference palette.

**Tech Stack:** FastAPI/SQLAlchemy backend (existing), Next.js/TypeScript/Tailwind/shadcn frontend (existing), `recharts` (new).

## Global Constraints

- Every new backend route: `dependencies=[Depends(require_role(UserRole.ADMIN))]`, no `require_csrf_header` (read-only GETs, matching `GET /api/admin/providers`'s precedent).
- `window` query param: `Literal[7, 30, 90]`, default `30` — FastAPI/Pydantic 422s any other value automatically.
- Audit log pagination: fixed page size **25**, 1-indexed `page`.
- Chart colors (from the `dataviz` skill's validated reference palette, already-validated — no re-validation needed since these hex values are used unmodified): sequential blue `#2a78d6` (light) / `#3987e5` (dark) for all 8 magnitude/trend charts; the error-rate chart uses the status palette's `critical` red `#d03b3b` (same value both modes) since it represents system health, not a generic series — paired with a text label ("Error rate"), never color alone, per the skill's status-color rule.
- Every chart: 2px line/bar strokes, a `recharts` `Tooltip`, a `CartesianGrid` using the existing `border` Tailwind token for its stroke color, one y-axis only (no dual-axis charts), zero-filled time buckets (handled server-side, not client-side) so a quiet period reads as a flat line at 0, not a gap.
- Follow the existing design system exactly — `rounded-xl`/`ring-1 ring-foreground/10` (`Card`), `border-border/60`, `text-muted-foreground`, sentence-case labels (never tracked-out ALL-CAPS eyebrows) — no new visual language for this section, per this session's `frontend-design` skill consultation.
- No frontend component-test infrastructure exists in this repo (confirmed in Specs 2-3) — coverage is `npx tsc --noEmit` + `npm run build` + a manual smoke-check note, same as every prior Phase 5 frontend task. Pure-function modules (`auditLogFilters.ts`) get real unit tests, matching `adminUserFilters.ts`/`jobFilters.ts`.

---

### Task 1: `app/core/admin_analytics.py` — bucketing & JSON-meta aggregation helpers

**Files:**
- Create: `app/core/admin_analytics.py`
- Test: `tests/test_admin_analytics_helpers.py`

**Interfaces:**
- Produces: `since_for_window(window_days: int, now: datetime) -> datetime`,
  `bucket_size_days(window_days: int) -> int`,
  `time_series(timestamps: list[datetime], window_days: int, now: datetime) -> list[dict]`,
  `rate_series(total_timestamps: list[datetime], failure_timestamps: list[datetime], window_days: int, now: datetime) -> list[dict]`,
  `top_n_by_meta_field(metas: list[dict | None], field: str, n: int = 10) -> list[dict]`,
  `sum_meta_field(metas: list[dict | None], field: str) -> int`.
  Every `dict` a time-series function returns has the shape `{"date": "YYYY-MM-DD", "value": <int|float>}`. `top_n_by_meta_field` returns `{"label": str, "value": int}` dicts, sorted by `value` descending.

These are pure functions — no DB access, no imports from `app.database`/`app.models`. Tasks 3-4 call them with results already fetched from the DB.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_admin_analytics_helpers.py
from datetime import datetime, timedelta, timezone

from app.core.admin_analytics import (
    bucket_size_days,
    rate_series,
    since_for_window,
    sum_meta_field,
    time_series,
    top_n_by_meta_field,
)

NOW = datetime(2026, 9, 12, 12, 0, 0, tzinfo=timezone.utc)


def test_since_for_window_subtracts_days():
    assert since_for_window(7, NOW) == NOW - timedelta(days=7)


def test_bucket_size_days_is_daily_for_7_and_30():
    assert bucket_size_days(7) == 1
    assert bucket_size_days(30) == 1


def test_bucket_size_days_is_weekly_for_90():
    assert bucket_size_days(90) == 7


def test_time_series_counts_per_day_bucket():
    since = since_for_window(7, NOW)
    timestamps = [since + timedelta(hours=1), since + timedelta(hours=2), since + timedelta(days=1, hours=3)]
    points = time_series(timestamps, 7, NOW)
    assert len(points) == 8  # since.date() through NOW.date() inclusive, 8 calendar days
    assert points[0]["date"] == since.date().isoformat()
    assert points[0]["value"] == 2
    assert points[1]["value"] == 1
    assert points[2]["value"] == 0  # zero-filled, not skipped


def test_time_series_empty_window_still_returns_zero_filled_points():
    points = time_series([], 7, NOW)
    assert len(points) == 8
    assert all(p["value"] == 0 for p in points)


def test_time_series_weekly_buckets_for_90_day_window():
    since = since_for_window(90, NOW)
    timestamps = [since + timedelta(hours=1), since + timedelta(days=6, hours=1)]  # same weekly bucket
    points = time_series(timestamps, 90, NOW)
    assert points[0]["value"] == 2
    # 90 days / 7-day buckets = 13 buckets (ceil), not 90 daily points
    assert len(points) < 20


def test_rate_series_computes_failure_over_total_per_bucket():
    since = since_for_window(7, NOW)
    totals = [since + timedelta(hours=1), since + timedelta(hours=2), since + timedelta(hours=3)]
    failures = [since + timedelta(hours=1)]
    points = rate_series(totals, failures, 7, NOW)
    assert points[0]["value"] == round(1 / 3, 4)


def test_rate_series_zero_total_in_bucket_reports_zero_not_divide_error():
    points = rate_series([], [], 7, NOW)
    assert all(p["value"] == 0.0 for p in points)


def test_top_n_by_meta_field_counts_case_insensitively():
    metas = [{"query": "Data Scientist"}, {"query": "data scientist"}, {"query": "ML Engineer"}]
    result = top_n_by_meta_field(metas, "query")
    assert result[0] == {"label": "data scientist", "value": 2}
    assert result[1] == {"label": "ml engineer", "value": 1}


def test_top_n_by_meta_field_skips_missing_and_blank_values():
    metas = [{"query": "x"}, {}, None, {"query": ""}, {"query": "  "}]
    result = top_n_by_meta_field(metas, "query")
    assert result == [{"label": "x", "value": 1}]


def test_top_n_by_meta_field_respects_n_limit():
    metas = [{"query": f"role-{i}"} for i in range(15)]
    result = top_n_by_meta_field(metas, "query", n=10)
    assert len(result) == 10


def test_sum_meta_field_adds_numeric_values():
    metas = [{"result_count": 5}, {"result_count": 3}, {"result_count": 0}]
    assert sum_meta_field(metas, "result_count") == 8


def test_sum_meta_field_skips_missing_and_non_numeric():
    metas = [{"result_count": 5}, {}, None, {"result_count": "oops"}]
    assert sum_meta_field(metas, "result_count") == 5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_analytics_helpers.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.admin_analytics'`

- [ ] **Step 3: Write the implementation**

```python
# app/core/admin_analytics.py
"""Shared time-bucketing and JSON-meta aggregation helpers for the admin
observability routes (GET /api/admin/overview and /analytics). Kept
separate from the routes themselves so this logic has one tested home
instead of two copies — see
docs/superpowers/specs/2026-09-12-phase5-admin-observability-design.md.

Pure functions only, no DB access — callers fetch rows/timestamps/meta
dicts from the DB first and pass the results in here.

JSON-field aggregation (top-N labels, summed counts) is done in Python
after fetching a window's rows, not in SQL — the `meta` column is a JSON
blob and SQLite/Postgres don't share a portable way to aggregate inside
it, same reasoning as job_dedup.py's existing JSON-backed counts.
"""
from collections import Counter
from datetime import date, datetime, timedelta


def since_for_window(window_days: int, now: datetime) -> datetime:
    """Start of the window: `now` minus `window_days` days."""
    return now - timedelta(days=window_days)


def bucket_size_days(window_days: int) -> int:
    """1-day buckets for 7/30-day windows, 7-day (weekly) buckets for the
    90-day window — a 90-day daily series is 90 mostly-noise points on a
    chart this size."""
    return 7 if window_days == 90 else 1


def _bucket_start(dt: datetime, since: datetime, bucket_days: int) -> date:
    """Floors `dt` to the start of its bucket, counting bucket boundaries
    forward from `since` (not from `dt` itself) so every timestamp in the
    same bucket floors to the same date regardless of its own
    time-of-day."""
    days_since_start = (dt.date() - since.date()).days
    bucket_index = days_since_start // bucket_days
    return since.date() + timedelta(days=bucket_index * bucket_days)


def _bucket_boundaries(window_days: int, now: datetime) -> tuple[datetime, int, date, date]:
    since = since_for_window(window_days, now)
    bucket_days = bucket_size_days(window_days)
    return since, bucket_days, since.date(), now.date()


def time_series(timestamps: list[datetime], window_days: int, now: datetime) -> list[dict]:
    """Buckets a list of already-window-filtered timestamps into
    {"date": "YYYY-MM-DD", "value": count} points, one per bucket,
    covering the FULL window even when a bucket has zero events — a
    sparse series would otherwise skip dates and misrepresent a chart's
    x-axis."""
    since, bucket_days, start, end = _bucket_boundaries(window_days, now)
    counts: Counter[date] = Counter()
    for ts in timestamps:
        counts[_bucket_start(ts, since, bucket_days)] += 1

    points = []
    cursor = start
    while cursor <= end:
        points.append({"date": cursor.isoformat(), "value": counts.get(cursor, 0)})
        cursor += timedelta(days=bucket_days)
    return points


def rate_series(
    total_timestamps: list[datetime], failure_timestamps: list[datetime], window_days: int, now: datetime
) -> list[dict]:
    """Like time_series, but each point is a failure-rate (0.0-1.0) over
    its bucket's total count, not a raw count. A bucket with zero total
    events reports rate 0.0 (not a divide-by-zero) — an empty bucket has
    no errors to report."""
    since, bucket_days, start, end = _bucket_boundaries(window_days, now)
    totals: Counter[date] = Counter()
    failures: Counter[date] = Counter()
    for ts in total_timestamps:
        totals[_bucket_start(ts, since, bucket_days)] += 1
    for ts in failure_timestamps:
        failures[_bucket_start(ts, since, bucket_days)] += 1

    points = []
    cursor = start
    while cursor <= end:
        total = totals.get(cursor, 0)
        rate = (failures.get(cursor, 0) / total) if total else 0.0
        points.append({"date": cursor.isoformat(), "value": round(rate, 4)})
        cursor += timedelta(days=bucket_days)
    return points


def top_n_by_meta_field(metas: list[dict | None], field: str, n: int = 10) -> list[dict]:
    """Counts frequency of `meta[field]` across a list of event `meta`
    dicts, case-insensitively (values are lower-cased and stripped before
    counting, so "Data Scientist" and "data scientist" count as one
    label), and returns the top `n` as [{"label", "value"}] sorted by
    count descending. Missing/blank values are skipped, not counted as a
    label."""
    counter: Counter[str] = Counter()
    for meta in metas:
        if not meta:
            continue
        value = meta.get(field)
        if not value or not isinstance(value, str):
            continue
        normalized = value.strip().lower()
        if normalized:
            counter[normalized] += 1
    return [{"label": label, "value": count} for label, count in counter.most_common(n)]


def sum_meta_field(metas: list[dict | None], field: str) -> int:
    """Sums a numeric `meta[field]` across a list of event `meta` dicts.
    Missing or non-numeric values contribute 0, not an error — a job
    search's meta always has result_count, but this stays defensive
    against any future event that omits it."""
    total = 0
    for meta in metas:
        if not meta:
            continue
        value = meta.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total += value
    return total
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_admin_analytics_helpers.py -v`
Expected: PASS (13 tests)

- [ ] **Step 5: Commit**

```bash
git add app/core/admin_analytics.py tests/test_admin_analytics_helpers.py
git commit -m "feat(backend): admin_analytics time-bucketing + JSON-meta aggregation helpers"
```

---

### Task 2: `search_jobs` — record `location` in job-search usage events

**Files:**
- Modify: `app/api/jobs.py` (both `record_event(..., event_type="job_search", ...)` calls)
- Test: `tests/test_jobs_search_route.py` (extend existing file — find its current tests for the success/failure `record_event` calls first)

**Interfaces:** No new interfaces — `location` is already a `search_jobs` parameter (`app/api/jobs.py:63`), just not yet threaded into `record_event`'s `meta`.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_jobs_search_route.py` (read the file first to match its exact fixture/import style — it already has tests asserting `meta["query"]`/`meta["result_count"]` for both the success and failure paths; add a `location` assertion alongside each, don't duplicate the whole test):

```python
def test_successful_search_records_location_in_meta(client_and_user, db_session):
    # Reuse this file's existing success-path fixture setup, then:
    client, user = client_and_user
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search?keywords=engineer&location=london")
    assert resp.status_code == 200
    event = db_session.query(UsageEvent).filter_by(event_type="job_search", success=True).one()
    assert event.meta["location"] == "london"


def test_failed_search_records_location_in_meta(client_and_user, db_session):
    # Reuse this file's existing failure-path fixture setup (FakeJobProvider
    # raising JobProviderError), then:
    client, user = client_and_user
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search?keywords=engineer&location=berlin")
    assert resp.status_code == 502
    event = db_session.query(UsageEvent).filter_by(event_type="job_search", success=False).one()
    assert event.meta["location"] == "berlin"
```

(The exact fixture names — `client_and_user`, the failing-provider override — must match what this file already uses; read it before writing these two tests so they slot into the existing suite rather than redeclaring fixtures.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_jobs_search_route.py -k location -v`
Expected: FAIL — `meta["location"]` raises `KeyError` (the two `record_event` calls don't set it yet)

- [ ] **Step 3: Implement**

In `app/api/jobs.py`, change both `record_event` calls (around lines 94-97 and 106-109):

```python
            record_event(
                db, user_id=current_user.id, event_type="job_search", provider="adzuna",
                success=False, meta={"result_count": 0, "query": keywords, "location": location, "error": str(exc)[:500]},
            )
```

```python
        record_event(
            db, user_id=current_user.id, event_type="job_search", provider="adzuna",
            success=True, meta={"result_count": len(result.jobs), "query": keywords, "location": location},
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_jobs_search_route.py -v`
Expected: PASS (all tests in the file, including the 2 new ones — confirms no regression on the existing `query`/`result_count` assertions)

- [ ] **Step 5: Commit**

```bash
git add app/api/jobs.py tests/test_jobs_search_route.py
git commit -m "feat(backend): record search location in job_search usage events"
```

---

### Task 3: `GET /api/admin/overview`

**Files:**
- Create: `app/api/admin_analytics.py`
- Modify: `app/main.py`
- Test: `tests/test_admin_analytics_api.py`

**Interfaces:**
- Consumes: `since_for_window`, `sum_meta_field` (Task 1); `get_or_create`, `_PROVIDERS` (`app/core/provider_settings.py`, `app/api/admin_providers.py`); `_provider_row` (`app/api/admin_providers.py` — reused, not reimplemented).
- Produces: `router` (`APIRouter`), mounted at `/api/admin` in `main.py`, so this route resolves as `GET /api/admin/overview`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_admin_analytics_api.py
import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin_analytics import router as admin_analytics_router
from app.core.security import create_access_token, hash_password
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.job import Job
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    regular = User(
        id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U", role=UserRole.USER
    )
    admin = User(
        id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm", role=UserRole.ADMIN
    )
    db_session.add_all([regular, admin])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_analytics_router, prefix="/api/admin")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin


def test_regular_user_forbidden(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/overview")
    assert resp.status_code == 403


def test_overview_rejects_invalid_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=15")
    assert resp.status_code == 422


def test_overview_defaults_to_30_day_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview")
    assert resp.status_code == 200
    assert resp.json()["data"]["window_days"] == 30


def test_overview_counts_users_by_created_and_last_login(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    new_user = User(
        id=str(uuid.uuid4()), email="new@example.com", password_hash=hash_password("x"), full_name="N",
        role=UserRole.USER, created_at=now, last_login_at=now,
    )
    old_user = User(
        id=str(uuid.uuid4()), email="old@example.com", password_hash=hash_password("x"), full_name="O",
        role=UserRole.USER, created_at=now - timedelta(days=40), last_login_at=now - timedelta(days=40),
    )
    db_session.add_all([new_user, old_user])
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    data = resp.json()["data"]
    assert data["total_users"] == 4  # regular, admin, new_user, old_user
    assert data["new_users"] == 1  # only new_user created in last 30 days
    assert data["active_users"] == 1  # only new_user logged in in last 30 days


def test_overview_counts_resume_uploads_in_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Resume(
        id=str(uuid.uuid4()), user_id=regular.id, original_filename="r.pdf", storage_path="r.pdf",
        file_type="pdf", file_size_bytes=1, uploaded_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resume_uploads"] == 1


def test_overview_excludes_resume_upload_outside_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Resume(
        id=str(uuid.uuid4()), user_id=regular.id, original_filename="r.pdf", storage_path="r.pdf",
        file_type="pdf", file_size_bytes=1, uploaded_at=now - timedelta(days=40),
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resume_uploads"] == 0


def test_overview_counts_resumes_generated_in_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(ResumeVersion(
        id=str(uuid.uuid4()), user_id=regular.id, job_description_id=str(uuid.uuid4()), version_number=1,
        structured_profile={}, ats_score={}, match_result={}, created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resumes_generated"] == 1


def test_overview_usage_event_metrics(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 10, "query": "x"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=False, meta={"result_count": 0, "query": "x", "error": "boom"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_export", provider=None,
                   success=True, meta=None, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="llm_request", provider="anthropic",
                   success=True, meta=None, created_at=now),
        # outside the window — must not count toward anything
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 999, "query": "old"}, created_at=now - timedelta(days=40)),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    data = resp.json()["data"]
    assert data["jobs_searched"] == 2  # both job_search events, success and failure alike
    assert data["jobs_returned"] == 10  # sum of result_count on successful searches only
    assert data["jobs_exported"] == 1
    assert data["llm_usage"] == 1
    assert data["api_usage"] == 4  # every event_type combined, window-bounded
    assert data["errors"] == 1  # the one success=False row


def test_overview_includes_provider_health(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview")
    providers = resp.json()["data"]["providers"]
    provider_ids = {p["id"] for p in providers}
    assert provider_ids == {"adzuna", "anthropic"}
    for p in providers:
        assert set(p.keys()) == {"id", "enabled", "connected", "request_count_24h", "error_count_24h"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_analytics_api.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.admin_analytics'`

- [ ] **Step 3: Implement `app/api/admin_analytics.py`**

```python
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin_providers import _PROVIDERS, _provider_row
from app.core.admin_analytics import since_for_window, sum_meta_field
from app.core.deps import require_role
from app.core.provider_settings import get_or_create
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

router = APIRouter()

Window = Literal[7, 30, 90]


def _count(db: Session, model, *where) -> int:
    """Small shared helper — every count in this route follows the same
    `select(func.count()).select_from(model).where(...)` shape (matching
    `admin.py`'s `_is_last_active_admin` and `admin_providers.py`'s count
    queries; this codebase never uses the legacy `Session.query()` API),
    so it's factored out once rather than repeated 5 times."""
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return db.scalar(stmt)


@router.get("/overview", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_overview(window: Window = Query(default=30), db: Session = Depends(get_db)):
    now = utcnow()
    since = since_for_window(window, now)

    total_users = _count(db, User)
    active_users = _count(db, User, User.last_login_at >= since)
    new_users = _count(db, User, User.created_at >= since)
    resume_uploads = _count(db, Resume, Resume.uploaded_at >= since)
    resumes_generated = _count(db, ResumeVersion, ResumeVersion.created_at >= since)

    window_events = db.scalars(select(UsageEvent).where(UsageEvent.created_at >= since)).all()
    job_search_events = [e for e in window_events if e.event_type == "job_search"]
    successful_job_search_metas = [e.meta for e in job_search_events if e.success]

    jobs_searched = len(job_search_events)
    jobs_returned = sum_meta_field(successful_job_search_metas, "result_count")
    jobs_exported = sum(1 for e in window_events if e.event_type == "job_export" and e.success)
    llm_usage = sum(1 for e in window_events if e.event_type == "llm_request")
    api_usage = len(window_events)
    errors = sum(1 for e in window_events if not e.success)

    providers = []
    for provider_id, kind in _PROVIDERS:
        row = get_or_create(db, provider_id, kind)
        full_row = _provider_row(db, row)
        providers.append({
            "id": full_row["id"],
            "enabled": full_row["enabled"],
            "connected": full_row["connected"],
            "request_count_24h": full_row["request_count_24h"],
            "error_count_24h": full_row["error_count_24h"],
        })
    db.commit()  # get_or_create's rare self-heal-on-first-use path may have added a row

    return {"data": {
        "window_days": window,
        "total_users": total_users,
        "active_users": active_users,
        "new_users": new_users,
        "resume_uploads": resume_uploads,
        "resumes_generated": resumes_generated,
        "jobs_searched": jobs_searched,
        "jobs_returned": jobs_returned,
        "jobs_exported": jobs_exported,
        "llm_usage": llm_usage,
        "api_usage": api_usage,
        "errors": errors,
        "providers": providers,
    }, "error": None}
```

- [ ] **Step 4: Wire the router into `main.py`**

Add `admin_analytics` to the existing import line (alphabetical insert):

```python
from app.api import admin, admin_analytics, admin_providers, auth, job_descriptions, job_states, jobs, profile, resume, resume_versions
```

Add the include, near `admin_providers.router`'s:

```python
app.include_router(admin_analytics.router, prefix="/api/admin", tags=["admin"])
```

- [ ] **Step 5: Run tests, expect GREEN**

Run: `python -m pytest tests/test_admin_analytics_api.py -v`
Expected: PASS (all tests)

- [ ] **Step 6: Commit**

```bash
git add app/api/admin_analytics.py app/main.py tests/test_admin_analytics_api.py
git commit -m "feat(backend): GET /api/admin/overview with windowed dashboard metrics"
```

---

### Task 4: `GET /api/admin/analytics`

**Files:**
- Modify: `app/api/admin_analytics.py`
- Modify: `tests/test_admin_analytics_api.py`

**Interfaces:**
- Consumes: `time_series`, `rate_series`, `top_n_by_meta_field` (Task 1).
- Produces: adds `get_analytics` to the same router — resolves as `GET /api/admin/analytics`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_admin_analytics_api.py`:

```python
def test_analytics_rejects_invalid_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=15")
    assert resp.status_code == 422


def test_analytics_returns_all_nine_datasets(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics")
    data = resp.json()["data"]
    expected_keys = {
        "window_days", "users_over_time", "resume_generations", "job_searches", "jobs_discovered",
        "most_searched_roles", "most_searched_locations", "job_sources", "ai_usage", "error_rates",
    }
    assert set(data.keys()) == expected_keys


def test_analytics_users_over_time_counts_new_users_per_bucket(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(User(
        id=str(uuid.uuid4()), email="fresh@example.com", password_hash=hash_password("x"), full_name="F",
        role=UserRole.USER, created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["users_over_time"]
    assert sum(p["value"] for p in points) == 3  # regular + admin + fresh, all created "now" in fixture setup


def test_analytics_jobs_discovered_uses_job_first_seen_at(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Job(
        id=str(uuid.uuid4()), source="adzuna", external_id="ext-1", title="Engineer", company="Acme",
        location="London", description="d", requirements=[], skills=[], url="http://x", first_seen_at=now, last_seen_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["jobs_discovered"]
    assert sum(p["value"] for p in points) == 1


def test_analytics_most_searched_roles_from_query_meta(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 1, "query": "Data Scientist", "location": "London"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 1, "query": "data scientist", "location": "london"}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    roles = resp.json()["data"]["most_searched_roles"]
    locations = resp.json()["data"]["most_searched_locations"]
    assert roles[0] == {"label": "data scientist", "value": 2}
    assert locations[0] == {"label": "london", "value": 2}


def test_analytics_job_sources_grouped_by_provider(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(UsageEvent(
        id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
        success=True, meta={"result_count": 1, "query": "x"}, created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    sources = resp.json()["data"]["job_sources"]
    assert sources == [{"label": "adzuna", "value": 1}]


def test_analytics_error_rates_reflects_failure_ratio(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta=None, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=False, meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["error_rates"]
    assert sum(p["value"] for p in points) == 0.5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_analytics_api.py -k analytics -v`
Expected: FAIL — route doesn't exist yet (404s become assertion failures on `resp.json()["data"]`)

- [ ] **Step 3: Implement — add to `app/api/admin_analytics.py`**

Add these imports:

```python
from app.core.admin_analytics import rate_series, time_series, top_n_by_meta_field
from app.models.job import Job
```

Add the route:

```python
@router.get("/analytics", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_analytics(window: Window = Query(default=30), db: Session = Depends(get_db)):
    now = utcnow()
    since = since_for_window(window, now)

    new_user_ts = db.scalars(select(User.created_at).where(User.created_at >= since)).all()
    resume_version_ts = db.scalars(select(ResumeVersion.created_at).where(ResumeVersion.created_at >= since)).all()
    job_first_seen_ts = db.scalars(select(Job.first_seen_at).where(Job.first_seen_at >= since)).all()

    window_events = db.scalars(select(UsageEvent).where(UsageEvent.created_at >= since)).all()
    job_search_events = [e for e in window_events if e.event_type == "job_search"]
    llm_events = [e for e in window_events if e.event_type == "llm_request"]

    job_search_ts = [e.created_at for e in job_search_events]
    llm_ts = [e.created_at for e in llm_events]
    all_event_ts = [e.created_at for e in window_events]
    failed_event_ts = [e.created_at for e in window_events if not e.success]

    successful_search_metas = [e.meta for e in job_search_events if e.success]

    source_counts: dict[str, int] = {}
    for e in job_search_events:
        if e.provider:
            source_counts[e.provider] = source_counts.get(e.provider, 0) + 1
    job_sources = [{"label": label, "value": value} for label, value in sorted(source_counts.items(), key=lambda kv: -kv[1])]

    return {"data": {
        "window_days": window,
        "users_over_time": time_series(new_user_ts, window, now),
        "resume_generations": time_series(resume_version_ts, window, now),
        "job_searches": time_series(job_search_ts, window, now),
        "jobs_discovered": time_series(job_first_seen_ts, window, now),
        "most_searched_roles": top_n_by_meta_field(successful_search_metas, "query"),
        "most_searched_locations": top_n_by_meta_field(successful_search_metas, "location"),
        "job_sources": job_sources,
        "ai_usage": time_series(llm_ts, window, now),
        "error_rates": rate_series(all_event_ts, failed_event_ts, window, now),
    }, "error": None}
```

- [ ] **Step 4: Run tests, expect GREEN**

Run: `python -m pytest tests/test_admin_analytics_api.py -v`
Expected: PASS (all tests, both `overview` and `analytics`)

- [ ] **Step 5: Commit**

```bash
git add app/api/admin_analytics.py tests/test_admin_analytics_api.py
git commit -m "feat(backend): GET /api/admin/analytics with 9 chart datasets"
```

---

### Task 5: `GET /api/admin/audit-log`

**Files:**
- Modify: `app/api/admin_analytics.py`
- Modify: `tests/test_admin_analytics_api.py`

**Interfaces:**
- Consumes: `AuditLog` (`app/models/audit.py`), `User` (`app/models/user.py`).
- Produces: adds `get_audit_log` to the same router — `GET /api/admin/audit-log`. Response shape: `{"data": {"rows": [...], "total": int, "page": int, "page_size": 25}, "error": None}`, each row `{"id", "user_id", "email", "action", "target_type", "target_id", "meta", "created_at"}`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_admin_analytics_api.py`:

```python
from app.models.audit import AuditLog


def test_audit_log_lists_rows_newest_first(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_user_update", target_type="user",
                  target_id=regular.id, meta={"role": {"from": "USER", "to": "ADMIN"}}, created_at=now - timedelta(hours=1)),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_provider_update", target_type="provider",
                  target_id="adzuna", meta={"enabled": {"from": True, "to": False}}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log")
    data = resp.json()["data"]
    assert data["total"] == 2
    assert data["page"] == 1
    assert data["page_size"] == 25
    assert data["rows"][0]["action"] == "admin_provider_update"  # newest first
    assert data["rows"][0]["email"] == admin.email
    assert data["rows"][1]["action"] == "admin_user_update"


def test_audit_log_filters_by_actor(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
        AuditLog(id=str(uuid.uuid4()), user_id=regular.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get(f"/api/admin/audit-log?actor={regular.id}")
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["rows"][0]["user_id"] == regular.id


def test_audit_log_filters_by_action(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_user_delete", target_type="user",
                  target_id=regular.id, meta={}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log?action=admin_user_delete")
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["rows"][0]["action"] == "admin_user_delete"


def test_audit_log_filters_by_date_range(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now - timedelta(days=10)),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get(f"/api/admin/audit-log?from_={(now - timedelta(days=1)).isoformat()}")
    data = resp.json()["data"]
    assert data["total"] == 1


def test_audit_log_paginates(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    for i in range(30):
        db_session.add(AuditLog(
            id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
            meta=None, created_at=now - timedelta(minutes=i),
        ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    page1 = client.get("/api/admin/audit-log?page=1").json()["data"]
    page2 = client.get("/api/admin/audit-log?page=2").json()["data"]
    assert len(page1["rows"]) == 25
    assert len(page2["rows"]) == 5
    assert page1["total"] == 30
    assert {r["id"] for r in page1["rows"]}.isdisjoint({r["id"] for r in page2["rows"]})


def test_audit_log_row_with_no_actor_has_null_email(client_and_users, db_session):
    client, regular, admin = client_and_users
    db_session.add(AuditLog(
        id=str(uuid.uuid4()), user_id=None, action="login", target_type=None, target_id=None,
        meta=None, created_at=utcnow(),
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log")
    row = resp.json()["data"]["rows"][0]
    assert row["user_id"] is None
    assert row["email"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_analytics_api.py -k audit_log -v`
Expected: FAIL — route doesn't exist yet

- [ ] **Step 3: Implement — add to `app/api/admin_analytics.py`**

Add these imports:

`datetime` is already imported bare by Task 3's header (`from datetime import datetime`), reused directly for the `from_`/`to` query-param types below — no new datetime import needed. Add:

```python
from app.models.audit import AuditLog

_AUDIT_PAGE_SIZE = 25
```

Add the route:

```python
@router.get("/audit-log", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_audit_log(
    actor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from_"),
    to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog, User.email).outerjoin(User, AuditLog.user_id == User.id)
    if actor:
        stmt = stmt.where(AuditLog.user_id == actor)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if from_ is not None:
        stmt = stmt.where(AuditLog.created_at >= from_)
    if to is not None:
        stmt = stmt.where(AuditLog.created_at <= to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    ordered = stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * _AUDIT_PAGE_SIZE).limit(_AUDIT_PAGE_SIZE)
    results = db.execute(ordered).all()

    rows = [{
        "id": log.id,
        "user_id": log.user_id,
        "email": email,
        "action": log.action,
        "target_type": log.target_type,
        "target_id": log.target_id,
        "meta": log.meta,
        "created_at": log.created_at.isoformat(),
    } for log, email in results]

    return {"data": {"rows": rows, "total": total, "page": page, "page_size": _AUDIT_PAGE_SIZE}, "error": None}
```

(`func` is already imported by Task 3's `from sqlalchemy import func, select` line — no import change needed here.)

Query-param name: `from` is a Python keyword, so the parameter is named `from_` with `alias="from_"` above for a same-named query string (`?from_=...`, not `?from=...`) — simpler than fighting the keyword collision with an alias mismatch. Task 10's `auditLogFilters.ts` sends `from_` on the wire to match exactly — both sides already agree, nothing to reconcile.

- [ ] **Step 4: Run tests, expect GREEN**

Run: `python -m pytest tests/test_admin_analytics_api.py -v`
Expected: PASS (all tests — overview, analytics, and audit-log)

- [ ] **Step 5: Commit**

```bash
git add app/api/admin_analytics.py tests/test_admin_analytics_api.py
git commit -m "feat(backend): GET /api/admin/audit-log with actor/action/date filters + pagination"
```

---

### Task 6: Full backend-suite verification

**Files:** none (verification only).

- [ ] Run `python -m pytest -q` from `backend/` — expect all pass (baseline was 503 passed/2 skipped before this spec; should be higher, no regressions).
- [ ] Commit nothing (verification-only) — if anything fails, fix forward in a new commit.

---

### Task 7: Frontend types + proxy routes + `AdminNav` update

**Files:**
- Modify: `frontend/src/lib/types.ts`
- Modify: `frontend/src/components/admin/AdminNav.tsx`
- Create: `frontend/src/app/api/admin/overview/route.ts`
- Create: `frontend/src/app/api/admin/analytics/route.ts`
- Create: `frontend/src/app/api/admin/audit-log/route.ts`

**Interfaces:**
- Consumes: the exact JSON shapes from Tasks 3-5.
- Produces: `OverviewMetrics`, `AnalyticsData`, `AuditLogRow`, `AuditLogResponse`, `TimeSeriesPoint`, `BreakdownPoint` types — Tasks 8-10 import these.

- [ ] **Step 1: Add types to `frontend/src/lib/types.ts`** (near `ProviderTestResult`, the end of the existing admin-related types):

```ts
export type TimeSeriesPoint = { date: string; value: number };
export type BreakdownPoint = { label: string; value: number };

export type OverviewMetrics = {
  window_days: number;
  total_users: number;
  active_users: number;
  new_users: number;
  resume_uploads: number;
  resumes_generated: number;
  jobs_searched: number;
  jobs_returned: number;
  jobs_exported: number;
  llm_usage: number;
  api_usage: number;
  errors: number;
  providers: {
    id: string;
    enabled: boolean;
    connected: boolean;
    request_count_24h: number;
    error_count_24h: number;
  }[];
};

export type AnalyticsData = {
  window_days: number;
  users_over_time: TimeSeriesPoint[];
  resume_generations: TimeSeriesPoint[];
  job_searches: TimeSeriesPoint[];
  jobs_discovered: TimeSeriesPoint[];
  most_searched_roles: BreakdownPoint[];
  most_searched_locations: BreakdownPoint[];
  job_sources: BreakdownPoint[];
  ai_usage: TimeSeriesPoint[];
  error_rates: TimeSeriesPoint[];
};

export type AuditLogRow = {
  id: string;
  user_id: string | null;
  email: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown> | null;
  created_at: string;
};

export type AuditLogResponse = {
  rows: AuditLogRow[];
  total: number;
  page: number;
  page_size: number;
};
```

- [ ] **Step 2: Proxy routes** — query-string passthrough, matching `frontend/src/app/api/jobs/search/route.ts`'s exact pattern (verify that file's current content first, don't assume this snippet is still byte-identical):

`frontend/src/app/api/admin/overview/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search;
  return proxyToBackend(`/api/admin/overview${query}`, request);
}
```

`frontend/src/app/api/admin/analytics/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search;
  return proxyToBackend(`/api/admin/analytics${query}`, request);
}
```

`frontend/src/app/api/admin/audit-log/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search;
  return proxyToBackend(`/api/admin/audit-log${query}`, request);
}
```

None pass `{csrf: true}` — all three are read-only GETs, matching `GET /api/admin/providers`'s proxy route.

- [ ] **Step 3: Update `AdminNav`** — append 3 tabs to the existing array:

```tsx
const TABS = [
  { label: "Users", href: "/admin" },
  { label: "Providers", href: "/admin/providers" },
  { label: "Overview", href: "/admin/overview" },
  { label: "Analytics", href: "/admin/analytics" },
  { label: "Audit Logs", href: "/admin/audit-log" },
];
```

(No other change to `AdminNav.tsx` — its active-link logic already uses strict `pathname === tab.href` equality, verified correct for `/admin` vs. `/admin/providers` in Spec 3's review, and that same logic is unambiguous for these 3 new distinct paths too.)

- [ ] **Step 4: Typecheck**

Run: `npx tsc --noEmit` from `frontend/`
Expected: no errors (nothing consumes the new types yet, but they must compile standalone)

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/components/admin/AdminNav.tsx frontend/src/app/api/admin/overview frontend/src/app/api/admin/analytics frontend/src/app/api/admin/audit-log
git commit -m "feat(frontend): admin observability types + proxy routes + nav tabs"
```

---

### Task 8: `recharts` dependency + `/admin/overview` page

**Files:**
- Modify: `frontend/package.json` (via `npm install`)
- Create: `frontend/src/components/admin/OverviewWindowSelector.tsx`
- Create: `frontend/src/components/admin/OverviewMetrics.tsx`
- Create: `frontend/src/app/admin/overview/page.tsx`

**Interfaces:**
- Consumes: `OverviewMetrics` type (Task 7), `serverGet` (`frontend/src/lib/api.ts`).

- [ ] **Step 1: Install `recharts`**

Run: `npm install recharts` from `frontend/`
Expected: adds `recharts` to `package.json`'s dependencies, updates `package-lock.json`. Note the installed version in your task report.

- [ ] **Step 2: `OverviewWindowSelector`** — a plain `<select>` driving `router.push`, same shape as `AdminUserFilters.tsx` (read that file's exact styling classes first and reuse them verbatim, don't approximate):

```tsx
"use client";

import { useRouter } from "next/navigation";

export function OverviewWindowSelector({ window, basePath }: { window: number; basePath: string }) {
  const router = useRouter();
  return (
    <select
      value={window}
      onChange={(e) => router.push(`${basePath}?window=${e.target.value}`)}
      className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
    >
      <option value={7}>Last 7 days</option>
      <option value={30}>Last 30 days</option>
      <option value={90}>Last 90 days</option>
    </select>
  );
}
```

(`basePath` is passed in so this same component can drive both `/admin/overview` and `/admin/analytics` in Task 9 — a single reusable selector rather than two near-identical copies.)

- [ ] **Step 3: `OverviewMetrics`** — the metric-card grid + provider-health strip:

```tsx
import type { OverviewMetrics as OverviewMetricsData } from "@/lib/types";
import { cn } from "@/lib/utils";

const METRIC_LABELS: Record<string, string> = {
  total_users: "Total users",
  active_users: "Active users",
  new_users: "New users",
  resume_uploads: "Resume uploads",
  resumes_generated: "Resumes generated",
  jobs_searched: "Jobs searched",
  jobs_returned: "Jobs returned",
  jobs_exported: "Jobs exported",
  llm_usage: "AI requests",
  api_usage: "API calls",
  errors: "Errors",
};

const METRIC_KEYS = Object.keys(METRIC_LABELS) as (keyof typeof METRIC_LABELS)[];

export function OverviewMetrics({ data }: { data: OverviewMetricsData }) {
  return (
    <div className="flex flex-col gap-8">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {METRIC_KEYS.map((key) => (
          <div key={key} className="rounded-xl bg-card p-4 ring-1 ring-foreground/10">
            <p className="text-sm text-muted-foreground">{METRIC_LABELS[key]}</p>
            <p className="mt-1 text-2xl font-semibold tabular-nums">
              {(data[key as keyof OverviewMetricsData] as number).toLocaleString()}
            </p>
          </div>
        ))}
      </div>
      <div>
        <h2 className="mb-3 text-sm font-medium text-muted-foreground">Provider health</h2>
        <div className="flex flex-col gap-2">
          {data.providers.map((p) => (
            <div key={p.id} className="flex items-center gap-3 rounded-lg border border-border/60 px-3 py-2 text-sm">
              <span
                className={cn(
                  "size-2 rounded-full",
                  p.connected && p.enabled ? "bg-emerald-500" : "bg-muted-foreground"
                )}
              />
              <span className="font-medium capitalize">{p.id}</span>
              <span className="text-muted-foreground">
                {p.enabled ? "Enabled" : "Disabled"} · {p.connected ? "Connected" : "Not configured"}
              </span>
              <span className="ml-auto text-muted-foreground">{p.error_count_24h} errors (24h)</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 4: `/admin/overview` page**

```tsx
import { AdminNav } from "@/components/admin/AdminNav";
import { OverviewMetrics } from "@/components/admin/OverviewMetrics";
import { OverviewWindowSelector } from "@/components/admin/OverviewWindowSelector";
import { serverGet } from "@/lib/api";
import type { OverviewMetrics as OverviewMetricsData } from "@/lib/types";

function parseWindow(value: string | string[] | undefined): 7 | 30 | 90 {
  const n = Number(Array.isArray(value) ? value[0] : value);
  return n === 7 || n === 90 ? n : 30;
}

export default async function AdminOverviewPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const window = parseWindow(sp.window);
  const { body } = await serverGet<OverviewMetricsData>(`/api/admin/overview?window=${window}`);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Overview</h1>
      <p className="mb-8 text-sm text-muted-foreground">System-wide activity and provider health at a glance.</p>
      <AdminNav />
      <div className="mb-6">
        <OverviewWindowSelector window={window} basePath="/admin/overview" />
      </div>
      {body.data ? (
        <OverviewMetrics key={window} data={body.data} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load overview metrics.</p>
      )}
    </main>
  );
}
```

- [ ] **Step 5: Verify**

Run: `npx tsc --noEmit && npm run build` from `frontend/`
Expected: both clean, `/admin/overview` registered as a dynamic route in the build output.

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/components/admin/OverviewWindowSelector.tsx frontend/src/components/admin/OverviewMetrics.tsx frontend/src/app/admin/overview
git commit -m "feat(frontend): /admin/overview page with metric cards + provider health"
```

---

### Task 9: `/admin/analytics` page — 9 `recharts` charts

**Files:**
- Create: `frontend/src/components/admin/AnalyticsCharts.tsx`
- Create: `frontend/src/app/admin/analytics/page.tsx`

**Interfaces:**
- Consumes: `AnalyticsData`, `TimeSeriesPoint`, `BreakdownPoint` (Task 7), `OverviewWindowSelector` (Task 8), `recharts` (Task 8's install).

- [ ] **Step 1: `AnalyticsCharts`**

Per the `dataviz` skill's guidance applied in this plan's Global Constraints: sequential blue for the 8 magnitude/trend charts, status-critical red (with a text label, never color alone) for the error-rate line; thin 2px strokes; a `Tooltip` and `CartesianGrid` on every chart; one y-axis each.

```tsx
"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { AnalyticsData, BreakdownPoint, TimeSeriesPoint } from "@/lib/types";

const CHART_BLUE = "#2a78d6";
const CHART_CRITICAL = "#d03b3b";
const GRID_STROKE = "var(--border)";
const AXIS_FILL = "var(--muted-foreground)";

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl bg-card p-4 ring-1 ring-foreground/10">
      <h3 className="mb-3 text-sm font-medium text-muted-foreground">{title}</h3>
      <ResponsiveContainer width="100%" height={220}>
        {children as React.ReactElement}
      </ResponsiveContainer>
    </div>
  );
}

function TrendChart({ data, color }: { data: TimeSeriesPoint[]; color: string }) {
  return (
    <LineChart data={data}>
      <CartesianGrid stroke={GRID_STROKE} strokeDasharray="3 3" vertical={false} />
      <XAxis dataKey="date" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} />
      <YAxis tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} width={32} />
      <Tooltip />
      <Line type="monotone" dataKey="value" stroke={color} strokeWidth={2} dot={false} />
    </LineChart>
  );
}

function RankingChart({ data }: { data: BreakdownPoint[] }) {
  return (
    <BarChart data={data} layout="vertical" margin={{ left: 24 }}>
      <CartesianGrid stroke={GRID_STROKE} strokeDasharray="3 3" horizontal={false} />
      <XAxis type="number" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} />
      <YAxis type="category" dataKey="label" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} width={110} />
      <Tooltip />
      <Bar dataKey="value" fill={CHART_BLUE} radius={[0, 4, 4, 0]} />
    </BarChart>
  );
}

export function AnalyticsCharts({ data }: { data: AnalyticsData }) {
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <ChartCard title="Users over time"><TrendChart data={data.users_over_time} color={CHART_BLUE} /></ChartCard>
      <ChartCard title="Resume generations"><TrendChart data={data.resume_generations} color={CHART_BLUE} /></ChartCard>
      <ChartCard title="Job searches"><TrendChart data={data.job_searches} color={CHART_BLUE} /></ChartCard>
      <ChartCard title="Jobs discovered"><TrendChart data={data.jobs_discovered} color={CHART_BLUE} /></ChartCard>
      <ChartCard title="AI usage"><TrendChart data={data.ai_usage} color={CHART_BLUE} /></ChartCard>
      <ChartCard title="Error rate">
        <TrendChart data={data.error_rates} color={CHART_CRITICAL} />
      </ChartCard>
      <ChartCard title="Most searched roles"><RankingChart data={data.most_searched_roles} /></ChartCard>
      <ChartCard title="Most searched locations"><RankingChart data={data.most_searched_locations} /></ChartCard>
      <ChartCard title="Job sources"><RankingChart data={data.job_sources} /></ChartCard>
    </div>
  );
}
```

`GRID_STROKE`/`AXIS_FILL` reference this project's existing theme tokens directly — `frontend/src/app/globals.css` defines `--border`/`--muted-foreground` as full `oklch(...)` values (not HSL triples), so `var(--border)` is the correct reference with no `hsl()` wrapper.

- [ ] **Step 2: `/admin/analytics` page**

```tsx
import { AdminNav } from "@/components/admin/AdminNav";
import { AnalyticsCharts } from "@/components/admin/AnalyticsCharts";
import { OverviewWindowSelector } from "@/components/admin/OverviewWindowSelector";
import { serverGet } from "@/lib/api";
import type { AnalyticsData } from "@/lib/types";

function parseWindow(value: string | string[] | undefined): 7 | 30 | 90 {
  const n = Number(Array.isArray(value) ? value[0] : value);
  return n === 7 || n === 90 ? n : 30;
}

export default async function AdminAnalyticsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const window = parseWindow(sp.window);
  const { body } = await serverGet<AnalyticsData>(`/api/admin/analytics?window=${window}`);

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Analytics</h1>
      <p className="mb-8 text-sm text-muted-foreground">Trends and breakdowns across the selected window.</p>
      <AdminNav />
      <div className="mb-6">
        <OverviewWindowSelector window={window} basePath="/admin/analytics" />
      </div>
      {body.data ? (
        <AnalyticsCharts key={window} data={body.data} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load analytics.</p>
      )}
    </main>
  );
}
```

- [ ] **Step 3: Verify**

Run: `npx tsc --noEmit && npm run build` from `frontend/`
Expected: both clean, `/admin/analytics` registered as a dynamic route.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/admin/AnalyticsCharts.tsx frontend/src/app/admin/analytics
git commit -m "feat(frontend): /admin/analytics page with 9 recharts charts"
```

---

### Task 10: `auditLogFilters.ts` + `/admin/audit-log` page

**Files:**
- Create: `frontend/src/lib/auditLogFilters.ts`
- Test: `frontend/src/lib/auditLogFilters.test.ts`
- Create: `frontend/src/components/admin/AuditLogFilters.tsx`
- Create: `frontend/src/components/admin/AuditLogTable.tsx`
- Create: `frontend/src/app/admin/audit-log/page.tsx`

**Interfaces:**
- Consumes: `AuditLogRow`, `AuditLogResponse` (Task 7).
- Produces: `AuditLogFilterState`, `DEFAULT_AUDIT_LOG_FILTERS`, `parseAuditLogFilters`, `auditLogFiltersToQueryString` — same shape as `adminUserFilters.ts`.

- [ ] **Step 1: Write the failing test** for the pure-function module (matches `adminUserFilters.test.ts`'s style — read that file first for its exact `describe`/`it` conventions before writing this one):

```ts
// frontend/src/lib/auditLogFilters.test.ts
import { describe, expect, it } from "vitest";

import {
  auditLogFiltersToQueryString,
  DEFAULT_AUDIT_LOG_FILTERS,
  parseAuditLogFilters,
} from "@/lib/auditLogFilters";

describe("parseAuditLogFilters", () => {
  it("returns defaults when nothing is set", () => {
    expect(parseAuditLogFilters({})).toEqual(DEFAULT_AUDIT_LOG_FILTERS);
  });

  it("parses all fields including page", () => {
    expect(
      parseAuditLogFilters({ actor: "u1", action: "login", from_: "2026-01-01", to: "2026-02-01", page: "2" })
    ).toEqual({ actor: "u1", action: "login", from_: "2026-01-01", to: "2026-02-01", page: "2" });
  });

  it("takes the first value when a param is duplicated", () => {
    expect(parseAuditLogFilters({ actor: ["u1", "u2"] })).toEqual({ ...DEFAULT_AUDIT_LOG_FILTERS, actor: "u1" });
  });
});

describe("auditLogFiltersToQueryString", () => {
  it("omits empty fields", () => {
    expect(auditLogFiltersToQueryString(DEFAULT_AUDIT_LOG_FILTERS)).toBe("");
  });

  it("includes only set fields", () => {
    const qs = auditLogFiltersToQueryString({ ...DEFAULT_AUDIT_LOG_FILTERS, actor: "u1", action: "login" });
    expect(qs).toBe("actor=u1&action=login");
  });

  it("resets page to empty when filters change (caller's job, not this function's — verify page passes through unchanged)", () => {
    const qs = auditLogFiltersToQueryString({ ...DEFAULT_AUDIT_LOG_FILTERS, page: "3" });
    expect(qs).toBe("page=3");
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm test -- auditLogFilters` from `frontend/`
Expected: FAIL — module doesn't exist

- [ ] **Step 3: Implement `auditLogFilters.ts`**

```ts
export type AuditLogFilterState = {
  actor: string;
  action: string;
  from_: string;
  to: string;
  page: string;
};

export const DEFAULT_AUDIT_LOG_FILTERS: AuditLogFilterState = {
  actor: "",
  action: "",
  from_: "",
  to: "",
  page: "",
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

export function parseAuditLogFilters(
  searchParams: Record<string, string | string[] | undefined>
): AuditLogFilterState {
  return {
    actor: firstValue(searchParams.actor),
    action: firstValue(searchParams.action),
    from_: firstValue(searchParams.from_),
    to: firstValue(searchParams.to),
    page: firstValue(searchParams.page),
  };
}

export function auditLogFiltersToQueryString(filters: AuditLogFilterState): string {
  const params = new URLSearchParams();
  if (filters.actor) params.set("actor", filters.actor);
  if (filters.action) params.set("action", filters.action);
  if (filters.from_) params.set("from_", filters.from_);
  if (filters.to) params.set("to", filters.to);
  if (filters.page) params.set("page", filters.page);
  return params.toString();
}
```

- [ ] **Step 4: Run test, expect GREEN**

Run: `npm test -- auditLogFilters` from `frontend/`
Expected: PASS (6 tests)

- [ ] **Step 5: `AuditLogFilters` component** (mirrors `AdminUserFilters.tsx` exactly — actor as a free-text input rather than a dropdown, since there's no existing "list all admins" endpoint this page should add just for a dropdown; action as a `<select>` of the known values):

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  auditLogFiltersToQueryString,
  type AuditLogFilterState,
} from "@/lib/auditLogFilters";

const KNOWN_ACTIONS = [
  "login",
  "register",
  "password_change",
  "account_deactivated",
  "admin_user_update",
  "admin_user_delete",
  "admin_provider_update",
];

export function AuditLogFilters({ initialFilters }: { initialFilters: AuditLogFilterState }) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: AuditLogFilterState) {
    setFilters(next);
    const qs = auditLogFiltersToQueryString({ ...next, page: "" }); // any filter change resets to page 1
    router.push(`/admin/audit-log${qs ? `?${qs}` : ""}`);
  }

  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <input
        value={filters.actor}
        onChange={(e) => apply({ ...filters, actor: e.target.value })}
        placeholder="Actor user ID"
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      />
      <select
        value={filters.action}
        onChange={(e) => apply({ ...filters, action: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All actions</option>
        {KNOWN_ACTIONS.map((a) => (
          <option key={a} value={a}>{a}</option>
        ))}
      </select>
      <input
        type="date"
        value={filters.from_}
        onChange={(e) => apply({ ...filters, from_: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      />
      <input
        type="date"
        value={filters.to}
        onChange={(e) => apply({ ...filters, to: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      />
    </div>
  );
}
```

- [ ] **Step 6: `AuditLogTable` component** — plain table matching `AdminUsersTable.tsx`'s markup, plus pagination:

```tsx
"use client";

import { useRouter } from "next/navigation";

import type { AuditLogResponse } from "@/lib/types";

export function AuditLogTable({ data, basePath, qs }: { data: AuditLogResponse; basePath: string; qs: string }) {
  const router = useRouter();
  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));

  function goToPage(page: number) {
    const params = new URLSearchParams(qs);
    params.set("page", String(page));
    router.push(`${basePath}?${params.toString()}`);
  }

  return (
    <div>
      <table className="w-full text-sm">
        <thead className="bg-muted/60 text-left">
          <tr>
            <th className="px-3 py-2">Time</th>
            <th className="px-3 py-2">Actor</th>
            <th className="px-3 py-2">Action</th>
            <th className="px-3 py-2">Target</th>
            <th className="px-3 py-2">Details</th>
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row) => (
            <tr key={row.id} className="border-t border-border/60">
              <td className="px-3 py-2 text-muted-foreground">{new Date(row.created_at).toLocaleString()}</td>
              <td className="px-3 py-2">{row.email ?? "—"}</td>
              <td className="px-3 py-2">{row.action}</td>
              <td className="px-3 py-2 text-muted-foreground">
                {row.target_type ? `${row.target_type}:${row.target_id}` : "—"}
              </td>
              <td className="max-w-xs truncate px-3 py-2 text-muted-foreground" title={JSON.stringify(row.meta)}>
                {row.meta ? JSON.stringify(row.meta) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.rows.length === 0 && (
        <p className="px-3 py-6 text-sm text-muted-foreground">No audit log entries match these filters.</p>
      )}
      <div className="mt-4 flex items-center justify-between text-sm">
        <span className="text-muted-foreground">
          Page {data.page} of {totalPages} ({data.total} total)
        </span>
        <div className="flex gap-2">
          <button
            disabled={data.page <= 1}
            onClick={() => goToPage(data.page - 1)}
            className="rounded-lg border border-input px-2.5 py-1 disabled:opacity-40"
          >
            Previous
          </button>
          <button
            disabled={data.page >= totalPages}
            onClick={() => goToPage(data.page + 1)}
            className="rounded-lg border border-input px-2.5 py-1 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 7: `/admin/audit-log` page**

```tsx
import { AdminNav } from "@/components/admin/AdminNav";
import { AuditLogFilters } from "@/components/admin/AuditLogFilters";
import { AuditLogTable } from "@/components/admin/AuditLogTable";
import { auditLogFiltersToQueryString, parseAuditLogFilters } from "@/lib/auditLogFilters";
import { serverGet } from "@/lib/api";
import type { AuditLogResponse } from "@/lib/types";

export default async function AdminAuditLogPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseAuditLogFilters(sp);
  const qs = auditLogFiltersToQueryString(filters);

  const { body } = await serverGet<AuditLogResponse>(`/api/admin/audit-log${qs ? `?${qs}` : ""}`);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Audit Logs</h1>
      <p className="mb-8 text-sm text-muted-foreground">A record of admin and account actions across the system.</p>
      <AdminNav />
      <AuditLogFilters key={qs} initialFilters={filters} />
      {body.data ? (
        <AuditLogTable key={qs} data={body.data} basePath="/admin/audit-log" qs={qs} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load the audit log.</p>
      )}
    </main>
  );
}
```

- [ ] **Step 8: Verify**

Run: `npm test && npx tsc --noEmit && npm run build` from `frontend/`
Expected: all clean, `/admin/audit-log` registered as a dynamic route.

- [ ] **Step 9: Manual smoke-check note** (same disclaimer as every prior Phase 5 frontend task — no browser automation in this environment): log in as ADMIN, visit `/admin/overview` and switch the 7/30/90 selector, visit `/admin/analytics` and confirm all 9 charts render with tooltips on hover, visit `/admin/audit-log`, filter by action, and page through results.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/lib/auditLogFilters.ts frontend/src/lib/auditLogFilters.test.ts frontend/src/components/admin/AuditLogFilters.tsx frontend/src/components/admin/AuditLogTable.tsx frontend/src/app/admin/audit-log
git commit -m "feat(frontend): /admin/audit-log page with filters + pagination"
```

---

### Task 11: Full-suite verification (final)

**Files:** none (verification only).

- [ ] Run `python -m pytest -q` from `backend/` — expect all pass, no regressions.
- [ ] Run `npm test && npx tsc --noEmit && npm run build` from `frontend/` — expect all clean.
- [ ] Commit nothing (verification-only) — if anything fails, fix forward in a new commit.
