# Phase 5 Spec 1: Usage Tracking Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `usage_events` table and instrument the 6 places in the backend where nothing currently records a job search, a job export, or an LLM completion, so later Phase 5 specs (dashboard, provider health, analytics) have real data to read.

**Architecture:** One new SQLAlchemy model + Alembic migration (`UsageEvent`/`usage_events`), one new pure core module (`app/core/usage_tracking.py`, mirrors `app/core/job_state.py`'s shape) exposing `record_event(db, ...)`, and six call sites across `app/api/jobs.py` and `app/api/job_descriptions.py` each wrapped in a fail-safe `try/except` so a tracking bug can never turn into a 500 on the user's real request. No new API routes, no frontend changes — this spec is instrumentation only.

**Tech Stack:** FastAPI, SQLAlchemy 2.0 (`Mapped`/`mapped_column`), Alembic, pytest, SQLite (dev/test), all matching the existing backend's conventions exactly (see `app/models/audit.py`/`app/core/job_state.py` for the patterns this plan reuses).

## Global Constraints

- Design doc: `docs/superpowers/specs/2026-09-09-phase5-usage-tracking-design.md` — read it before starting; this plan implements it exactly, including its pre-implementation correction of the instrumented-call-site list.
- `record_event()` never commits — the caller's existing `db.commit()` covers it (same convention as `app/core/job_dedup.py`; contrast with `app/core/job_state.py`, which commits itself because it has no wrapping route transaction to rely on — here every call site already commits or returns without needing to).
- Every call site wraps its `record_event` call in `try/except Exception`, calls `db.rollback()` first (a failed `db.commit()` — not just a failed `record_event()` — otherwise leaves the session in SQLAlchemy's pending-rollback state, so the next query on that session raises unhandled), then logs via `logger.warning(...)`, and never re-raises — a tracking failure must be invisible to the caller. *(Correction, added after Task 3's review: the task bodies below were originally written without `db.rollback()` — every `except Exception:` block in this plan now includes it; this was a real gap, not a style choice.)*
- Token counts are explicitly out of scope for this spec — every `llm_request` event's `meta` has no `tokens_used` key at all (not `null` — just absent, since nothing computes it yet).
- No new Pydantic schema, no new API route — nothing in this spec is exposed over HTTP.
- Migration numbering: this repo's latest is `migrations/versions/0008_job_states.py` (`revision = 'e1b4a7f92c3d'`) — the new migration's `down_revision` must be `'e1b4a7f92c3d'`.
- Backend commands run from `E:\career-intel-platform\backend`. Full suite: `python -m pytest -q`.

---

### Task 1: `UsageEvent` model + migration

**Files:**
- Create: `app/models/usage_event.py`
- Modify: `app/models/__init__.py` (register the new model, alphabetical position)
- Create: `migrations/versions/0009_usage_events.py`
- Test: `tests/test_models.py` (add one test function to the existing file — this is where `AuditLog`'s own model-level test already lives)

**Interfaces:**
- Produces: `UsageEvent` class with columns `id: str`, `user_id: str | None`, `event_type: str`, `provider: str | None`, `success: bool`, `meta: dict | None`, `created_at: datetime` — every later task imports `from app.models.usage_event import UsageEvent`.

- [ ] **Step 1: Write the failing model test**

Add to `tests/test_models.py`:

```python
def test_usage_event_model_round_trips(db_session):
    from app.models.usage_event import UsageEvent

    event = UsageEvent(
        user_id=None, event_type="job_search", provider="adzuna", success=True,
        meta={"result_count": 3, "query": "data scientist"},
    )
    db_session.add(event)
    db_session.commit()
    db_session.refresh(event)

    assert event.id is not None
    assert event.success is True
    assert event.meta == {"result_count": 3, "query": "data scientist"}
    assert event.created_at is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_models.py::test_usage_event_model_round_trips -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.usage_event'`

- [ ] **Step 3: Create the model**

Create `app/models/usage_event.py`:

```python
from datetime import datetime
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database import Base


class UsageEvent(Base):
    """Records volume/health for things nothing else persists: job
    searches, job exports, and LLM requests. Deliberately does NOT
    duplicate what's already countable elsewhere — resume uploads (Resume
    rows), resumes generated (ResumeVersion rows), and user counts
    (User.created_at/last_login_at) are queried directly by later specs
    rather than mirrored here. Shape mirrors AuditLog (app/models/audit.py)
    on purpose: same id/user_id/JSON-meta/created_at pattern."""

    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # "llm_request" | "job_search" | "job_export"
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)  # "anthropic" | "adzuna"
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
```

- [ ] **Step 4: Register the model in `app/models/__init__.py`**

Modify `app/models/__init__.py` — insert the import alphabetically (after `token`, before `user`) and add to `__all__`:

```python
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole
```

And in `__all__`, insert `"UsageEvent",` alphabetically, between `"ResumeVersion",` and `"User",` — the final list reads:

```python
__all__ = [
    "AuditLog",
    "Job",
    "JobDescription",
    "JobState",
    "PasswordResetToken",
    "RefreshToken",
    "Resume",
    "ResumeVersion",
    "UsageEvent",
    "User",
    "UserProfile",
    "UserRole",
]
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/test_models.py::test_usage_event_model_round_trips -v`
Expected: PASS

- [ ] **Step 6: Generate and write the migration**

Create `migrations/versions/0009_usage_events.py` (hand-written, matching `migrations/versions/0008_job_states.py`'s exact style — a fresh UUID for `revision`, e.g. generate one or reuse this literal):

```python
"""add usage_events table

Revision ID: f2c9d81a4b6e
Revises: e1b4a7f92c3d
Create Date: 2026-09-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f2c9d81a4b6e'
down_revision: Union[str, None] = 'e1b4a7f92c3d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('usage_events',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=True),
    sa.Column('event_type', sa.String(length=50), nullable=False),
    sa.Column('provider', sa.String(length=50), nullable=True),
    sa.Column('success', sa.Boolean(), nullable=False),
    sa.Column('meta', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_usage_events_user_id', 'usage_events', ['user_id'])
    op.create_index('ix_usage_events_created_at', 'usage_events', ['created_at'])
    op.create_index('ix_usage_events_type_created', 'usage_events', ['event_type', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_usage_events_type_created', table_name='usage_events')
    op.drop_index('ix_usage_events_created_at', table_name='usage_events')
    op.drop_index('ix_usage_events_user_id', table_name='usage_events')
    op.drop_table('usage_events')
```

The foreign key is declared inline on `create_table` (not via a later `op.create_foreign_key` ALTER) — this is what makes it SQLite-safe; migration 0007's Phase-3 postmortem Critical finding was specifically about the ALTER-style FK add, not this inline form (0008 already uses this same inline form successfully).

- [ ] **Step 7: Manually verify the migration against a real SQLite file**

`conftest.py`'s test fixture uses `Base.metadata.create_all()`, which does NOT run this migration — so this step is the only thing that actually proves it works, matching this repo's existing convention (no prior migration in this repo has an automated round-trip test either).

Run:
```bash
cd E:\career-intel-platform\backend
python -m alembic upgrade head
python -c "import sqlite3; con = sqlite3.connect('career_intel.db'); print(con.execute(\"SELECT sql FROM sqlite_master WHERE name='usage_events'\").fetchone())"
```
Expected: no error from `alembic upgrade head`, and the second command prints the `CREATE TABLE usage_events (...)` statement including the `user_id` foreign key and all three indexes.

- [ ] **Step 8: Commit**

```bash
git add app/models/usage_event.py app/models/__init__.py migrations/versions/0009_usage_events.py tests/test_models.py
git commit -m "feat(backend): UsageEvent model + migration 0009"
```

---

### Task 2: `usage_tracking.py` core module

**Files:**
- Create: `app/core/usage_tracking.py`
- Test: `tests/test_usage_tracking.py` (new file)

**Interfaces:**
- Consumes: `UsageEvent` from Task 1 (`app.models.usage_event`).
- Produces: `record_event(db: Session, *, user_id: str | None, event_type: str, provider: str | None = None, success: bool = True, meta: dict | None = None) -> UsageEvent` — every remaining task imports this exact signature from `app.core.usage_tracking`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_usage_tracking.py`:

```python
import uuid

from app.core.usage_tracking import record_event
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="usage@example.com", password_hash="x", full_name="Usage", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_record_event_creates_a_row_with_given_fields(db_session):
    user = _user(db_session)
    event = record_event(
        db_session, user_id=user.id, event_type="job_search", provider="adzuna",
        success=True, meta={"result_count": 5, "query": "engineer"},
    )
    db_session.commit()
    db_session.refresh(event)

    assert event.id is not None
    assert event.user_id == user.id
    assert event.event_type == "job_search"
    assert event.provider == "adzuna"
    assert event.success is True
    assert event.meta == {"result_count": 5, "query": "engineer"}


def test_record_event_defaults_meta_to_none_not_empty_dict(db_session):
    user = _user(db_session)
    event = record_event(db_session, user_id=user.id, event_type="job_export")
    db_session.commit()
    db_session.refresh(event)

    assert event.meta is None
    assert event.success is True  # default
    assert event.provider is None  # default


def test_record_event_does_not_commit_itself(db_session):
    """The caller's transaction owns the commit — record_event only adds to
    the session, matching app/core/job_dedup.py's convention (contrast
    with job_state.py, which commits itself because nothing else does)."""
    user = _user(db_session)
    record_event(db_session, user_id=user.id, event_type="job_search")

    assert db_session.query(UsageEvent).count() == 0  # nothing committed yet
    db_session.commit()
    assert db_session.query(UsageEvent).count() == 1


def test_two_events_with_different_types_are_independently_queryable(db_session):
    user = _user(db_session)
    record_event(db_session, user_id=user.id, event_type="job_search", provider="adzuna")
    record_event(db_session, user_id=user.id, event_type="llm_request", provider="anthropic", success=False)
    db_session.commit()

    assert db_session.query(UsageEvent).filter_by(event_type="job_search").count() == 1
    assert db_session.query(UsageEvent).filter_by(event_type="llm_request", success=False).count() == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_usage_tracking.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.usage_tracking'`

- [ ] **Step 3: Write the implementation**

Create `app/core/usage_tracking.py`:

```python
from sqlalchemy.orm import Session

from app.models.usage_event import UsageEvent


def record_event(
    db: Session,
    *,
    user_id: str | None,
    event_type: str,
    provider: str | None = None,
    success: bool = True,
    meta: dict | None = None,
) -> UsageEvent:
    """Adds a UsageEvent to the session — does NOT commit. The caller's
    existing transaction (the route's own db.commit()) persists it, same
    convention as app/core/job_dedup.py. Callers must wrap this call in
    try/except: a bug here (e.g. a non-JSON-serializable `meta`) must
    never surface as a 500 on the caller's real request."""
    event = UsageEvent(user_id=user_id, event_type=event_type, provider=provider, success=success, meta=meta)
    db.add(event)
    return event
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_usage_tracking.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add app/core/usage_tracking.py tests/test_usage_tracking.py
git commit -m "feat(backend): usage_tracking core module (record_event)"
```

---

### Task 3: Instrument `search_jobs` and `export_jobs` (`app/api/jobs.py`)

**Files:**
- Modify: `app/api/jobs.py:1-21` (imports), `:84-119` (`search_jobs`'s try block and return), `:224-231` (`export_jobs`'s post-workbook-build section)
- Test: `tests/test_jobs_search_route.py`, `tests/test_jobs_export_route.py` (add tests to existing files)

**Interfaces:**
- Consumes: `record_event` from Task 2 (`app.core.usage_tracking`).

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_jobs_search_route.py` (uses the existing `app_client` fixture already in that file):

```python
from app.models.usage_event import UsageEvent


def test_search_records_a_job_search_event_on_success(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params={"keywords": "data scientist"})

    events = db_session.query(UsageEvent).filter_by(event_type="job_search").all()
    assert len(events) == 1
    assert events[0].user_id == user.id
    assert events[0].provider == "adzuna"
    assert events[0].success is True
    assert events[0].meta["result_count"] == 1
    assert events[0].meta["query"] == "data scientist"


def test_search_records_a_failed_job_search_event_on_provider_error(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")

    assert resp.status_code == 502  # unchanged existing behavior
    events = db_session.query(UsageEvent).filter_by(event_type="job_search").all()
    assert len(events) == 1
    assert events[0].success is False
    assert "401" in events[0].meta["error"]


def test_search_still_succeeds_even_if_record_event_raises(app_client, monkeypatch):
    """Proves the fail-safe try/except actually works, not just that it's
    present in the code."""
    import app.api.jobs as jobs_module

    def _boom(*args, **kwargs):
        raise RuntimeError("tracking is broken")

    monkeypatch.setattr(jobs_module, "record_event", _boom)

    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})

    assert resp.status_code == 200
    assert db_session.query(UsageEvent).count() == 0  # the broken call recorded nothing, but didn't break the route either
```

Add to `tests/test_jobs_export_route.py` (its `app_client` fixture returns `client, user, db_session` and already sets the auth cookie; its module-level `_job(source="adzuna", external_id="1", **overrides)` helper builds an unsaved `Job` — the test must still `db_session.add`/`commit` it):

```python
from app.models.usage_event import UsageEvent


def test_export_records_a_job_export_event(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export", json={"job_ids": [job.id], "search_criteria": None}, headers=CSRF_HEADERS,
    )

    assert resp.status_code == 200
    events = db_session.query(UsageEvent).filter_by(event_type="job_export").all()
    assert len(events) == 1
    assert events[0].user_id == user.id
    assert events[0].provider is None
    assert events[0].success is True
    assert events[0].meta["job_count"] == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_jobs_search_route.py tests/test_jobs_export_route.py -v -k "event or record_event"`
Expected: FAIL — `search_jobs`/`export_jobs` don't write any `UsageEvent` yet, so the query assertions fail (0 rows found).

- [ ] **Step 3: Add imports and a module logger**

Modify `app/api/jobs.py` lines 1-21 — add `import logging` at the very top and `from app.core.usage_tracking import record_event` alphabetically among the `app.core` imports, plus a module-level logger after `router = APIRouter()`:

```python
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.job_dedup import count_sources, resolve_canonical
from app.core.job_export import build_export_workbook
from app.core.job_matching import compute_job_match
from app.core.job_provider import JobProvider, JobProviderError, SUPPORTED_COUNTRIES, get_job_provider
from app.core.job_state import hidden_job_ids, state_for_jobs
from app.core.job_upsert import upsert_jobs
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.rate_limit import limiter
from app.core.timeutil import utcnow
from app.core.usage_tracking import record_event
from app.database import get_db
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.job import JobSearchParams
from app.schemas.job_export import JobExportRequest

router = APIRouter()

logger = logging.getLogger(__name__)
```

- [ ] **Step 4: Instrument `search_jobs`**

`search_jobs` has no `db.commit()` of its own anywhere — `upsert_jobs(db, ...)` (called right after the provider lookup) commits its own writes internally. So each `record_event` call here needs its own explicit `db.commit()`, and the success-path call is placed after `upsert_jobs` runs (not before), so it isn't relying on flush timing from an unrelated commit.

Modify `app/api/jobs.py`'s `search_jobs` — replace:

```python
    try:
        result = await provider.search(params)
    except JobProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jobs = upsert_jobs(db, result.jobs)
```

with:

```python
    try:
        result = await provider.search(params)
    except JobProviderError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="job_search", provider="adzuna",
                success=False, meta={"result_count": 0, "query": keywords, "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed job search", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jobs = upsert_jobs(db, result.jobs)

    try:
        record_event(
            db, user_id=current_user.id, event_type="job_search", provider="adzuna",
            success=True, meta={"result_count": len(result.jobs), "query": keywords},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful job search", exc_info=True)
```

`keywords` is the route's own parameter (already in scope, same value `params.keywords` would give). The failure branch's `db.commit()` runs before the `raise`, so the recorded failure event is durably saved even though the request then 502s.

- [ ] **Step 5: Instrument `export_jobs`**

Modify `app/api/jobs.py`'s `export_jobs` — insert after `content = build_export_workbook(jobs, match_results, payload.search_criteria)` (currently line 224) and before the `filename = ...` line:

```python
    content = build_export_workbook(jobs, match_results, payload.search_criteria)

    try:
        record_event(
            db, user_id=current_user.id, event_type="job_export", provider=None,
            success=True, meta={"job_count": len(jobs)},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a job export", exc_info=True)

    filename = f"jobs-export-{utcnow().strftime('%Y-%m-%d')}.xlsx"
```

`export_jobs` never calls `db.commit()` anywhere else today (it only reads), so this is the first and only commit in that route — safe, since nothing else in the route mutates the session.

- [ ] **Step 6: Run tests to verify they pass**

Run: `python -m pytest tests/test_jobs_search_route.py tests/test_jobs_export_route.py -v`
Expected: all pass, including every pre-existing test in both files (no regressions).

- [ ] **Step 7: Commit**

```bash
git add app/api/jobs.py tests/test_jobs_search_route.py tests/test_jobs_export_route.py
git commit -m "feat(backend): instrument job search + job export with usage_events"
```

---

### Task 4: Instrument `match_job` (`app/api/jobs.py`)

**Files:**
- Modify: `app/api/jobs.py` (`match_job`'s conditional analyze block, currently lines 165-178)
- Test: `tests/test_jobs_match_route.py`

**Interfaces:**
- Consumes: `record_event` from Task 2, already imported into `app/api/jobs.py` by Task 3.

- [ ] **Step 1: Write the failing tests**

`tests/test_jobs_match_route.py`'s `app_client` fixture returns `client, db_session, fake_llm` (no `user` — each test creates its own); its module-level `_job(**overrides)` helper builds an unsaved `Job`. Add:

```python
from app.models.usage_event import UsageEvent


def test_match_records_an_llm_request_event_when_analyzing(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="usage-a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].provider == "anthropic"
    assert events[0].success is True
    assert "latency_ms" in events[0].meta


def test_match_records_no_llm_request_event_when_analysis_already_cached(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="usage-b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    client.get(f"/api/jobs/{job.id}/match")  # first call analyzes + records 1 event
    resp = client.get(f"/api/jobs/{job.id}/match")  # second call reuses cached analysis
    assert resp.status_code == 200
    assert fake_llm.call_count == 1

    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 1  # not 2


def test_match_records_a_failed_llm_request_event_on_analysis_error(app_client):
    client, db_session, fake_llm = app_client
    fake_llm.response = "not valid json"
    user = User(id=str(uuid.uuid4()), email="usage-c@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 502

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].success is False
    assert events[0].meta["error"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_jobs_match_route.py -v -k event`
Expected: FAIL (0 `UsageEvent` rows found where 1 is expected).

- [ ] **Step 3: Instrument the conditional analyze block**

Modify `app/api/jobs.py`'s `match_job` — replace:

```python
    if job.analysis is None:
        try:
            analysis = await analyze_job_description(llm, job.description)
        except JdAnalysisError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        job.analysis = analysis
```

with:

```python
    if job.analysis is None:
        start = time.monotonic()
        try:
            analysis = await analyze_job_description(llm, job.description)
        except JdAnalysisError as exc:
            try:
                record_event(
                    db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                    success=False, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": str(exc)[:500]},
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.warning("usage_tracking.record_event failed for a failed job match analysis", exc_info=True)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                success=True, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": None},
            )
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a successful job match analysis", exc_info=True)

        job.analysis = analysis
```

Add `import time` to the top of `app/api/jobs.py` (alongside the `import logging` Task 3 added). The success-path event isn't committed here individually — it rides along on the `db.commit()` a few lines further down in the same `if` block (`db.commit()` right after `job.requirements = _dedupe(...)`), so no extra commit is needed there (unlike the failure path, which must commit explicitly before raising, since nothing else in that branch will).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_jobs_match_route.py -v`
Expected: all pass, including every pre-existing test in the file.

- [ ] **Step 5: Commit**

```bash
git add app/api/jobs.py tests/test_jobs_match_route.py
git commit -m "feat(backend): instrument job match's JD analysis with usage_events"
```

---

### Task 5: Instrument `analyze_job_description_route` (`app/api/job_descriptions.py`)

**Files:**
- Modify: `app/api/job_descriptions.py:1-21` (imports), `:143-166` (`analyze_job_description_route`)
- Test: `tests/test_job_description_analyze_route.py`

**Interfaces:**
- Consumes: `record_event` from Task 2.

- [ ] **Step 1: Write the failing tests**

`tests/test_job_description_analyze_route.py`'s `client_and_users` fixture returns `client, user_a, user_b, jd, fake_llm, db_session`. Add:

```python
from app.models.usage_event import UsageEvent


def test_analyze_records_an_llm_request_event_on_success(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].provider == "anthropic"
    assert events[0].success is True


def test_analyze_records_a_failed_llm_request_event_on_malformed_response(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    fake_llm.response = "not valid json"
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 502

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].success is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_job_description_analyze_route.py -v -k event`
Expected: FAIL (0 `UsageEvent` rows found).

- [ ] **Step 3: Add imports**

Modify `app/api/job_descriptions.py` lines 1-23 — replace:

```python
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ats_score import compute_ats_score
from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.matching import compute_match
from app.core.rate_limit import limiter
from app.core.storage import StorageProvider, get_storage
from app.core.tailoring import TailoringError, generate_tailored_profile
from app.core.timeutil import utcnow
from app.core.url_fetch import UrlFetchError, fetch_and_extract_text
from app.core.version_serializers import _serialize_version, _summarize_version
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User
from app.pdf.classic_ats import TEMPLATES
from app.schemas.job_description import JobDescriptionCreate

router = APIRouter()
```

with:

```python
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ats_score import compute_ats_score
from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.matching import compute_match
from app.core.rate_limit import limiter
from app.core.storage import StorageProvider, get_storage
from app.core.tailoring import TailoringError, generate_tailored_profile
from app.core.timeutil import utcnow
from app.core.url_fetch import UrlFetchError, fetch_and_extract_text
from app.core.usage_tracking import record_event
from app.core.version_serializers import _serialize_version, _summarize_version
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User
from app.pdf.classic_ats import TEMPLATES
from app.schemas.job_description import JobDescriptionCreate

router = APIRouter()

logger = logging.getLogger(__name__)
```

(`MAX_RAW_TEXT_LENGTH`/`DEFAULT_TITLE_LENGTH`, currently right after `router = APIRouter()`, stay exactly where they are — the new `logger` line goes between `router = APIRouter()` and them.)

- [ ] **Step 4: Instrument the route**

Modify `app/api/job_descriptions.py`'s `analyze_job_description_route` — replace:

```python
    try:
        analysis = await analyze_job_description(llm, jd.raw_text)
    except JdAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jd.analysis = analysis
    jd.analyzed_at = utcnow()
    db.commit()
    return {"data": analysis, "error": None}
```

with:

```python
    start = time.monotonic()
    try:
        analysis = await analyze_job_description(llm, jd.raw_text)
    except JdAnalysisError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                success=False, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed JD analysis", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    try:
        record_event(
            db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
            success=True, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": None},
        )
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful JD analysis", exc_info=True)

    jd.analysis = analysis
    jd.analyzed_at = utcnow()
    db.commit()
    return {"data": analysis, "error": None}
```

The success-path event rides along on the existing `db.commit()` two lines later — no extra commit needed.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_job_description_analyze_route.py -v`
Expected: all pass, including every pre-existing test in the file.

- [ ] **Step 6: Commit**

```bash
git add app/api/job_descriptions.py tests/test_job_description_analyze_route.py
git commit -m "feat(backend): instrument JD analyze route with usage_events"
```

---

### Task 6: Instrument `tailor_job_description` (`app/api/job_descriptions.py`)

**Files:**
- Modify: `app/api/job_descriptions.py` (`tailor_job_description`'s conditional-analyze block and tailor-generation block, currently lines 203-214)
- Test: `tests/test_job_description_tailor_route.py`

**Interfaces:**
- Consumes: `record_event`, already imported into `app/api/job_descriptions.py` by Task 5.

- [ ] **Step 1: Write the failing tests**

`tests/test_job_description_tailor_route.py`'s `app_client` fixture returns `client, user, other, jd, fake_llm, storage, db_session`, with `jd.analysis` unset (`None`) by default — a plain `tailor` call analyzes then tailors (`fake_llm.call_count == 2`, per the file's own `test_tailor_creates_version_with_scores_and_pdf`). Add:

```python
from app.models.usage_event import UsageEvent


def test_tailor_records_llm_request_events_for_both_analyze_and_tailor(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=True).all()
    assert len(events) == 2  # one for the conditional analyze, one for the tailor call
    assert all(e.provider == "anthropic" for e in events)


def test_tailor_records_only_one_llm_request_event_when_analysis_already_cached(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)  # pre-caches jd.analysis, 1 event
    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 2  # 1 (cached analyze, no LLM call) + 1 (tailor)

    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 2  # +1 for tailor only


def test_tailor_records_a_failed_llm_request_event_on_fabrication_error(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    fake_llm.tailor_response = VALID_TAILOR_JSON.replace('"Python"', '"Python", "Rust"')
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 502

    succeeded = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=True).all()
    failed = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=False).all()
    assert len(succeeded) == 1  # the conditional analyze succeeded
    assert len(failed) == 1  # the tailor call fabricated a skill and TailoringError'd
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_job_description_tailor_route.py -v -k event`
Expected: FAIL (0 or fewer `UsageEvent` rows than expected).

- [ ] **Step 3: Instrument both LLM calls**

Modify `app/api/job_descriptions.py`'s `tailor_job_description` — replace:

```python
    if jd.analysis is None:
        try:
            jd.analysis = await analyze_job_description(llm, jd.raw_text)
        except JdAnalysisError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
        jd.analyzed_at = utcnow()
        db.commit()

    try:
        tailored_profile = await generate_tailored_profile(llm, resume.structured_profile or {}, jd.analysis)
    except TailoringError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
```

with:

```python
    if jd.analysis is None:
        analyze_start = time.monotonic()
        try:
            jd.analysis = await analyze_job_description(llm, jd.raw_text)
        except JdAnalysisError as exc:
            try:
                record_event(
                    db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                    success=False,
                    meta={"latency_ms": int((time.monotonic() - analyze_start) * 1000), "error": str(exc)[:500]},
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.warning("usage_tracking.record_event failed for a failed JD analysis in tailor", exc_info=True)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                success=True, meta={"latency_ms": int((time.monotonic() - analyze_start) * 1000), "error": None},
            )
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a successful JD analysis in tailor", exc_info=True)

        jd.analyzed_at = utcnow()
        db.commit()

    tailor_start = time.monotonic()
    try:
        tailored_profile = await generate_tailored_profile(llm, resume.structured_profile or {}, jd.analysis)
    except TailoringError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
                success=False, meta={"latency_ms": int((time.monotonic() - tailor_start) * 1000), "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed resume tailoring", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    try:
        record_event(
            db, user_id=current_user.id, event_type="llm_request", provider="anthropic",
            success=True, meta={"latency_ms": int((time.monotonic() - tailor_start) * 1000), "error": None},
        )
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful resume tailoring", exc_info=True)
```

The tailor-success event isn't committed here individually — it rides along on the `db.commit()` at the end of the route (`db.add(version); db.commit()`), same reasoning as every other success path in this plan.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_job_description_tailor_route.py -v`
Expected: all pass, including every pre-existing test in the file.

- [ ] **Step 5: Commit**

```bash
git add app/api/job_descriptions.py tests/test_job_description_tailor_route.py
git commit -m "feat(backend): instrument JD tailor route with usage_events"
```

---

### Task 7: Full-suite verification

**Files:** none (verification only)

- [ ] **Step 1: Run the full backend test suite**

Run: `cd E:\career-intel-platform\backend && python -m pytest -q`
Expected: all pass (413 + new tests from Tasks 1-6, 0 failures), no regressions in any file this plan didn't touch.

- [ ] **Step 2: Confirm no stray `usage_events` writes leak into unrelated tests**

Run: `python -m pytest -q -k "not usage and not job_search and not job_export and not match_route and not analyze_route and not tailor_route"`
Expected: still all pass — proves the new instrumentation doesn't alter behavior for any test that isn't specifically checking for `UsageEvent` rows (i.e. no accidental exception leakage, no accidental extra commit breaking a transaction-count assertion elsewhere).

- [ ] **Step 3: Commit nothing (verification-only task) — if either run fails, fix forward in a new commit before moving on**
