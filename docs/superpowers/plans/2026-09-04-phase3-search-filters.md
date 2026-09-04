# Phase 3 Spec 2: Search + Filters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An authenticated `GET /api/jobs/search` endpoint that calls Spec 1's `JobProvider`, persists every result into a global `jobs` table (upserting by `(source, external_id)`), and returns the persisted rows.

**Architecture:** Three layers, each independently testable: a `Job` SQLAlchemy model (the `jobs` table, no `user_id` — job listings are shared, objective data), `upsert_jobs()` in `app/core/job_upsert.py` (pure DB logic: query-existing, update-or-insert, one commit), and a thin `GET /api/jobs/search` route in `app/api/jobs.py` that builds `JobSearchParams` from query params, validates `country`, calls the provider, upserts, and serializes.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic — no new dependencies. Builds on Spec 1's `JobProvider`/`AdzunaProvider`/`JobSearchParams`/`NormalizedJob`/`JobSearchResult` (`app/core/job_provider.py`, `app/schemas/job.py`).

## Global Constraints

- Response envelope `{"data": ..., "error": None}` everywhere; error paths `raise HTTPException(...)`, never a hand-rolled envelope — matches every existing route.
- `GET /api/jobs/search` has no CSRF dependency, matching every other `GET` route in this codebase (CSRF is only required on mutating routes here) — even though it has a DB side effect (the upsert), that side effect is idempotent/non-destructive (re-fetching and re-caching public job listings), and it's protected the same way every other route is: `get_current_user` (auth required) + `@limiter.limit("10/minute")` (bounds how often it can fire, keyed per-IP).
- `jobs` table has **no `user_id`** — it's global/shared. Unique key is the pair `(source, external_id)`, not either field alone (the same `external_id` can legitimately appear under two different `source`s as two different jobs).
- Upsert semantics: on conflict `(source, external_id)`, **update every field** from the fresh `NormalizedJob` and bump `last_seen_at`; `first_seen_at` is set once at insert and never changed again.
- `country` query param is validated against `SUPPORTED_COUNTRIES` (added to `app/core/job_provider.py` in Task 3, derived from the same table `AdzunaProvider` already uses for currency) **before** the provider is ever called — an unrecognized code is a `400`, not a `502`.
- `results_per_page` is bounded `1-50` via FastAPI's own `Query(ge=1, le=50)` — an out-of-range value is a `422` before touching the provider.
- No filters beyond what `JobSearchParams` already has (`keywords`, `location`, `country`, `salary_min`, `salary_max`, `job_type`, `posted_within_days`, `page`, `results_per_page`) — no new filter fields in this spec.
- `JobProviderError` → `HTTPException(502)`, same convention as `TailoringError`/`JdAnalysisError` elsewhere in the codebase.
- Postgres-portable schema: `JSON`/`DateTime`/`Float`/`String`/`Text`, no native `ARRAY`/`JSONB`.
- `upsert_jobs(db, normalized_jobs)` takes zero FastAPI imports — pure SQLAlchemy `Session` + plain objects, directly unit-testable against the `db_session` fixture, no HTTP layer, no mocking.
- No job matching/scoring, no `experience_level`, no cross-source dedup beyond the `(source, external_id)` key, and no frontend — all later specs.

---

### Task 1: `Job` model + migration

**Files:**
- Create: `backend/app/models/job.py`
- Create: `backend/migrations/versions/0006_jobs.py`
- Test: `backend/tests/test_job_model.py`

**Interfaces:**
- Consumes: nothing (pure model/migration).
- Produces: `Job` model (`id`, `source`, `external_id`, `title`, `company`, `location`, `salary_min`, `salary_max`, `currency`, `employment_type`, `description`, `requirements`, `skills`, `url`, `posted_at`, `remote_type`, `first_seen_at`, `last_seen_at`) — Task 2's `upsert_jobs` and Task 3's route both import and use it.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_job_model.py
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.job import Job


def _job(source="adzuna", external_id="123", title="Engineer"):
    # first_seen_at/last_seen_at deliberately omitted — SQLAlchemy's
    # Python-side `default=` only fires when the attribute is unset, not
    # when explicitly assigned None, so leaving them out (rather than
    # passing None) is what actually exercises the column defaults.
    return Job(
        id=str(uuid.uuid4()), source=source, external_id=external_id, title=title,
        company="Acme", location="London", description="Build things.",
        requirements=[], skills=[], url="https://example.com/123",
    )


def test_create_job_with_defaults():
    job = _job()
    assert job.currency is None
    assert job.salary_min is None
    assert job.requirements == []
    assert job.skills == []


def test_unique_constraint_on_source_and_external_id(db_session):
    db_session.add(_job(source="adzuna", external_id="1"))
    db_session.commit()
    db_session.add(_job(source="adzuna", external_id="1"))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_same_external_id_different_source_is_allowed(db_session):
    db_session.add(_job(source="adzuna", external_id="1"))
    db_session.add(_job(source="indeed", external_id="1"))
    db_session.commit()  # must not raise
    assert db_session.query(Job).count() == 2


def test_first_seen_and_last_seen_default_to_now(db_session):
    db_session.add(_job())
    db_session.commit()
    job = db_session.query(Job).one()
    assert job.first_seen_at is not None
    assert job.last_seen_at is not None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_model.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.job'`

- [ ] **Step 3: Write `backend/app/models/job.py`**

```python
from datetime import datetime
import uuid

from sqlalchemy import JSON, DateTime, Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database import Base


class Job(Base):
    """A normalized job listing, shared across all users — not user-owned.
    Unique on (source, external_id): the same external_id can legitimately
    reappear under a different source as a genuinely different job."""

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_jobs_source_external_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    company: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requirements: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remote_type: Mapped[str | None] = mapped_column(String(20), nullable=True)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_model.py -v`
Expected: PASS (4/4)

- [ ] **Step 5: Write the migration `backend/migrations/versions/0006_jobs.py`**

```python
"""add jobs table

Revision ID: a3f8c91e5b2d
Revises: 9d2b6f14e7a3
Create Date: 2026-09-04 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3f8c91e5b2d'
down_revision: Union[str, None] = '9d2b6f14e7a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('jobs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('source', sa.String(length=50), nullable=False),
    sa.Column('external_id', sa.String(length=255), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('company', sa.String(length=255), nullable=False),
    sa.Column('location', sa.String(length=255), nullable=False),
    sa.Column('salary_min', sa.Float(), nullable=True),
    sa.Column('salary_max', sa.Float(), nullable=True),
    sa.Column('currency', sa.String(length=10), nullable=True),
    sa.Column('employment_type', sa.String(length=50), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('requirements', sa.JSON(), nullable=False),
    sa.Column('skills', sa.JSON(), nullable=False),
    sa.Column('url', sa.String(length=2000), nullable=False),
    sa.Column('posted_at', sa.DateTime(), nullable=True),
    sa.Column('remote_type', sa.String(length=20), nullable=True),
    sa.Column('first_seen_at', sa.DateTime(), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source', 'external_id', name='uq_jobs_source_external_id')
    )
    op.create_index('ix_jobs_source', 'jobs', ['source'])


def downgrade() -> None:
    op.drop_index('ix_jobs_source', table_name='jobs')
    op.drop_table('jobs')
```

- [ ] **Step 6: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: all prior tests still pass, plus the 4 new ones, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add backend/app/models/job.py backend/migrations/versions/0006_jobs.py backend/tests/test_job_model.py
git commit -m "feat(backend): Job model + migration 0006"
```

---

### Task 2: `upsert_jobs` — pure DB upsert logic

**Files:**
- Create: `backend/app/core/job_upsert.py`
- Test: `backend/tests/test_job_upsert.py`

**Interfaces:**
- Consumes: `Job` (Task 1), `NormalizedJob` (Spec 1, `app/schemas/job.py`).
- Produces: `upsert_jobs(db: Session, normalized_jobs: list[NormalizedJob]) -> list[Job]` — Task 3's route calls this directly after a successful provider search.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_upsert.py
from app.core.job_upsert import upsert_jobs
from app.models.job import Job
from app.schemas.job import NormalizedJob


def _normalized(external_id="1", source="adzuna", title="Engineer", salary_min=None):
    return NormalizedJob(
        external_id=external_id, source=source, title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
        salary_min=salary_min,
    )


def test_upsert_inserts_a_new_job(db_session):
    result = upsert_jobs(db_session, [_normalized()])
    assert len(result) == 1
    job = result[0]
    assert job.id is not None
    assert job.source == "adzuna"
    assert job.external_id == "1"
    assert job.title == "Engineer"
    assert job.first_seen_at is not None
    assert job.last_seen_at == job.first_seen_at
    assert db_session.query(Job).count() == 1


def test_upsert_updates_existing_job_and_bumps_last_seen_at_without_changing_first_seen_at(db_session):
    first = upsert_jobs(db_session, [_normalized(salary_min=None, title="Engineer")])[0]
    first_seen = first.first_seen_at
    last_seen_before = first.last_seen_at

    updated = upsert_jobs(db_session, [_normalized(salary_min=90000, title="Senior Engineer")])[0]

    assert db_session.query(Job).count() == 1  # no duplicate row
    assert updated.id == first.id
    assert updated.title == "Senior Engineer"
    assert updated.salary_min == 90000
    assert updated.first_seen_at == first_seen
    assert updated.last_seen_at >= last_seen_before


def test_upsert_keeps_different_external_ids_as_distinct_rows(db_session):
    upsert_jobs(db_session, [_normalized(external_id="1"), _normalized(external_id="2")])
    assert db_session.query(Job).count() == 2


def test_upsert_keeps_different_sources_with_same_external_id_as_distinct_rows(db_session):
    upsert_jobs(db_session, [
        _normalized(external_id="1", source="adzuna"),
        _normalized(external_id="1", source="indeed"),
    ])
    assert db_session.query(Job).count() == 2


def test_upsert_returns_empty_list_for_empty_input(db_session):
    assert upsert_jobs(db_session, []) == []
    assert db_session.query(Job).count() == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_upsert.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.job_upsert'`

- [ ] **Step 3: Write `backend/app/core/job_upsert.py`**

```python
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.job import Job
from app.schemas.job import NormalizedJob


def _apply_fields(job: Job, normalized: NormalizedJob) -> None:
    job.title = normalized.title
    job.company = normalized.company
    job.location = normalized.location
    job.salary_min = normalized.salary_min
    job.salary_max = normalized.salary_max
    job.currency = normalized.currency
    job.employment_type = normalized.employment_type
    job.description = normalized.description
    job.requirements = normalized.requirements
    job.skills = normalized.skills
    job.url = normalized.url
    job.posted_at = normalized.posted_at
    job.remote_type = normalized.remote_type


def upsert_jobs(db: Session, normalized_jobs: list[NormalizedJob]) -> list[Job]:
    """Upserts each NormalizedJob into the jobs table keyed on
    (source, external_id): updates every field + bumps last_seen_at for an
    existing row, inserts a new row with first_seen_at == last_seen_at for
    a new one. One shared timestamp for the whole batch (a single search's
    results all "arrive" at the same moment). One commit for the batch."""
    now = utcnow()
    result: list[Job] = []
    for normalized in normalized_jobs:
        existing = db.scalar(
            select(Job).where(Job.source == normalized.source, Job.external_id == normalized.external_id)
        )
        if existing is not None:
            _apply_fields(existing, normalized)
            existing.last_seen_at = now
            result.append(existing)
        else:
            job = Job(source=normalized.source, external_id=normalized.external_id, first_seen_at=now, last_seen_at=now)
            _apply_fields(job, normalized)
            db.add(job)
            result.append(job)
    db.commit()
    for job in result:
        db.refresh(job)
    return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_upsert.py -v`
Expected: PASS (5/5)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: all prior tests still pass, plus the 5 new ones, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/job_upsert.py backend/tests/test_job_upsert.py
git commit -m "feat(backend): upsert_jobs — pure DB upsert logic"
```

---

### Task 3: `GET /api/jobs/search` route

**Files:**
- Modify: `backend/app/core/job_provider.py` (add `SUPPORTED_COUNTRIES` export)
- Create: `backend/app/api/jobs.py`
- Modify: `backend/app/main.py` (register router)
- Test: `backend/tests/test_jobs_search_route.py`

**Interfaces:**
- Consumes: `JobProvider`/`JobProviderError`/`get_job_provider` (Spec 1), `JobSearchParams` (Spec 1), `upsert_jobs` (Task 2), `Job` (Task 1), `get_current_user` (`app/core/deps.py`).
- Produces: `GET /api/jobs/search` — the first Job Engine route callable end-to-end. No later task in this spec depends on it (Spec 3/4 will).

- [ ] **Step 1: Add `SUPPORTED_COUNTRIES` to `backend/app/core/job_provider.py`**

Add directly below the existing `_CURRENCY_BY_COUNTRY` dict definition:

```python
SUPPORTED_COUNTRIES = frozenset(_CURRENCY_BY_COUNTRY)
```

- [ ] **Step 2: Write the failing tests**

```python
# backend/tests/test_jobs_search_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.jobs import router as jobs_router
from app.core.job_provider import JobProvider, JobProviderError, get_job_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.user import User, UserRole
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def _normalized(external_id="1", title="Engineer"):
    return NormalizedJob(
        external_id=external_id, source="adzuna", title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
    )


class FakeJobProvider(JobProvider):
    def __init__(self):
        self.result = JobSearchResult(jobs=[_normalized()], total_results=1, page=1)
        self.error: Exception | None = None
        self.received_params: JobSearchParams | None = None

    async def search(self, params: JobSearchParams) -> JobSearchResult:
        self.received_params = params
        if self.error:
            raise self.error
        return self.result


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="jobs@example.com", password_hash="x", full_name="Jobs", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    fake_provider = FakeJobProvider()

    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_job_provider] = lambda: fake_provider
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, fake_provider, db_session


def test_search_persists_and_returns_jobs(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["total_results"] == 1
    assert body["page"] == 1
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["title"] == "Engineer"
    assert body["jobs"][0]["id"]
    assert db_session.query(Job).count() == 1
    assert fake_provider.received_params.keywords == "data scientist"


def test_search_rejects_unsupported_country_without_calling_provider(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"country": "xx"})
    assert resp.status_code == 400
    assert fake_provider.received_params is None
    assert db_session.query(Job).count() == 0


def test_search_returns_502_on_provider_error(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 502


def test_search_repeated_query_upserts_not_duplicates(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search")
    client.get("/api/jobs/search")
    assert db_session.query(Job).count() == 1


def test_search_requires_authentication(app_client):
    client, user, fake_provider, db_session = app_client
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 401


def test_search_maps_repeated_job_type_query_param(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params=[("job_type", "full_time"), ("job_type", "contract")])
    assert fake_provider.received_params.job_type == ["full_time", "contract"]


def test_search_rejects_results_per_page_over_50(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"results_per_page": 100})
    assert resp.status_code == 422
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_jobs_search_route.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.jobs'`

- [ ] **Step 4: Write `backend/app/api/jobs.py`**

```python
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.job_provider import JobProvider, JobProviderError, SUPPORTED_COUNTRIES, get_job_provider
from app.core.job_upsert import upsert_jobs
from app.core.rate_limit import limiter
from app.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job import JobSearchParams

router = APIRouter()


def _serialize(job: Job) -> dict:
    return {
        "id": job.id,
        "source": job.source,
        "external_id": job.external_id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "currency": job.currency,
        "employment_type": job.employment_type,
        "description": job.description,
        "requirements": job.requirements,
        "skills": job.skills,
        "url": job.url,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "remote_type": job.remote_type,
        "first_seen_at": job.first_seen_at.isoformat(),
        "last_seen_at": job.last_seen_at.isoformat(),
    }


@router.get("/search")
@limiter.limit("10/minute")
async def search_jobs(
    request: Request,
    keywords: str | None = None,
    location: str | None = None,
    country: str = "gb",
    salary_min: int | None = None,
    salary_max: int | None = None,
    job_type: list[str] | None = Query(None),
    posted_within_days: int | None = None,
    page: int = 1,
    results_per_page: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: JobProvider = Depends(get_job_provider),
):
    if country not in SUPPORTED_COUNTRIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported country: {country}")

    params = JobSearchParams(
        keywords=keywords,
        location=location,
        country=country,
        salary_min=salary_min,
        salary_max=salary_max,
        job_type=job_type,
        posted_within_days=posted_within_days,
        page=page,
        results_per_page=results_per_page,
    )

    try:
        result = await provider.search(params)
    except JobProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jobs = upsert_jobs(db, result.jobs)
    return {
        "data": {
            "jobs": [_serialize(job) for job in jobs],
            "total_results": result.total_results,
            "page": result.page,
        },
        "error": None,
    }
```

- [ ] **Step 5: Register the router in `backend/app/main.py`**

Change the import line:

```python
from app.api import admin, auth, job_descriptions, jobs, profile, resume, resume_versions
```

Add the registration, alphabetically after `job_descriptions`:

```python
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_jobs_search_route.py -v`
Expected: PASS (7/7)

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: all prior tests still pass, plus the 7 new ones, 0 failed.

- [ ] **Step 8: Commit**

```bash
git add backend/app/core/job_provider.py backend/app/api/jobs.py backend/app/main.py backend/tests/test_jobs_search_route.py
git commit -m "feat(backend): GET /api/jobs/search"
```

---

## Spec coverage check

- `Job` model / `jobs` table, global/shared, unique `(source, external_id)` — Task 1.
- Upsert semantics (update-on-conflict, bump `last_seen_at`, fix `first_seen_at`) — Task 2.
- `GET /api/jobs/search` wired to `JobSearchParams`, no new filter fields — Task 3.
- `country` validation before calling the provider — Task 3, Step 1 + route.
- `results_per_page` bounded 1-50 — Task 3, route's `Query(20, ge=1, le=50)`.
- `JobProviderError` → 502 — Task 3, route.
- Response envelope + persisted `id` in each job — Task 3, `_serialize`.
- Auth required, rate-limited, no CSRF (matches every other GET route) — Task 3, route decorators/dependencies.
- Test coverage matching the design doc's list (model constraint, upsert insert/update/distinct-rows, route happy-path/invalid-country/502/no-duplicate-on-repeat/auth) — Tasks 1-3.
