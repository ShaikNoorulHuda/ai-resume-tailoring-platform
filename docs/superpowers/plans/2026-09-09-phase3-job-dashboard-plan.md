# Phase 3, Spec 4: Job Dashboard + Detail + Save/Hide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the first Phase 3 frontend surface — a job results dashboard, a job detail page, and save/hide — on top of Specs 1-3's search/dedup/matching backend. Closes two backend gaps along the way: no endpoint returns a single job's own fields, and nothing persists a per-user save/hide decision.

**Architecture:** One new table (`job_states`, migration 0008) + a pure `app/core/job_state.py` module (mirrors `job_dedup.py`'s shape) + a new `app/api/job_states.py` router sharing the `/api/jobs` prefix with the existing `jobs.router`. `search_jobs` and `match_job` in `app/api/jobs.py` get small extensions (hidden-exclusion + state annotation; canonical resolution before caching). Frontend: 5 thin proxy routes mirroring the `job-descriptions` pattern, a shared `<JobCard>`/`<SaveHideButtons>` pair reused across all three new pages (`/jobs`, `/jobs/[id]`, `/jobs/saved`), and a pure `src/lib/jobFilters.ts` module for the dashboard's URL-synced filter state (the only frontend logic in this spec worth unit-testing — no component-rendering test library is installed in this codebase, and no prior spec added one).

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Alembic, pytest (backend — no new dependencies). Next.js 16 App Router, React 19, Tailwind, shadcn/ui primitives, vitest (frontend — no new dependencies).

## Global Constraints

- Design doc: `docs/superpowers/specs/2026-09-09-phase3-job-dashboard-design.md` (already approved — do not re-derive scope decisions, they're locked in).
- Out of scope (see design doc's "Explicitly out of scope" section): status tracking beyond saved/hidden, notes, sort/filter on the saved list, Excel export, search history, match % on list-view cards, new backend search filters beyond what Spec 2 already accepts, free-text AI match explanations.
- Save/hide is one mutually-exclusive `state` column (`"saved" | "hidden"`) — never two booleans. Neutral is the absence of a `job_states` row, not a third stored value.
- Hidden jobs are excluded **server-side**, scoped to the hiding user only — other users' searches are unaffected.
- No match % on `/jobs` list cards — only on `/jobs/[id]`, computed for exactly one job on demand.
- Any route that can trigger an LLM call is rate-limited `10/minute` via `app.core.rate_limit.limiter` (only `match_job` in this spec — unchanged from Spec 3, not re-declared).
- Every mutating route (`PUT`/`DELETE`) requires the CSRF header dependency (`require_csrf_header`); every `GET` route does not, matching the rest of the codebase.
- Frontend proxy routes are pure pass-through (`proxyToBackend`) — no business logic in `src/app/api/**`, matching the existing `job-descriptions`/`resume-versions` proxies.
- No new frontend dependencies (no `@testing-library/react` — this codebase's frontend tests are 100% pure-function/schema tests across 3 completed specs; keep that pattern, don't introduce component-rendering tests unilaterally).
- Run backend tests from `backend/`: `pytest tests/path/test.py -v`. Run frontend tests from `frontend/`: `npm test -- path/test.ts`.

---

### Task 1: `JobState` model + migration 0008

**Files:**
- Create: `backend/app/models/job_state.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/migrations/versions/0008_job_states.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `JobState` (columns `id`, `user_id`, `job_id`, `state`, `created_at`, `updated_at`) — Task 2's `app/core/job_state.py` is the only module that queries it directly.

- [ ] **Step 1: Write the model**

```python
# backend/app/models/job_state.py
from datetime import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database import Base


class JobState(Base):
    """A user's saved/hidden decision on one (canonical) job. Save and hide
    are mutually exclusive — one row per (user_id, job_id); `state` holds
    "saved" or "hidden". Neutral (never decided, or cleared back to
    neutral) is the absence of a row, not a third stored value."""

    __tablename__ = "job_states"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_job_states_user_job"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(10), nullable=False)  # "saved" | "hidden"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
```

- [ ] **Step 2: Register the model**

In `backend/app/models/__init__.py`, add the import and `__all__` entry (alphabetical, matching the existing list):

```python
from app.models.job_state import JobState
```

Add `"JobState",` to `__all__` in alphabetical position (after `"JobDescription"`, before `"PasswordResetToken"`).

- [ ] **Step 3: Write the migration**

```python
# backend/migrations/versions/0008_job_states.py
"""add job_states table

Revision ID: e1b4a7f92c3d
Revises: c6925c2f96c4
Create Date: 2026-09-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e1b4a7f92c3d'
down_revision: Union[str, None] = 'c6925c2f96c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('job_states',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('job_id', sa.String(length=36), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'job_id', name='uq_job_states_user_job')
    )
    op.create_index('ix_job_states_user_id', 'job_states', ['user_id'])
    op.create_index('ix_job_states_job_id', 'job_states', ['job_id'])


def downgrade() -> None:
    op.drop_index('ix_job_states_job_id', table_name='job_states')
    op.drop_index('ix_job_states_user_id', table_name='job_states')
    op.drop_table('job_states')
```

- [ ] **Step 4: Verify the migration actually applies on SQLite**

This is a plain `CREATE TABLE` (unlike Spec 3's `ALTER TABLE ADD CONSTRAINT`, which needed `batch_alter_table` to work on SQLite at all — Spec 3's final review caught that one as a Critical bug because `conftest.py`'s `Base.metadata.create_all()` never exercises the actual migration file). Verify it directly against a throwaway SQLite file rather than trusting `Base.metadata.create_all()` again:

Run (from `backend/`):
```bash
DATABASE_URL="sqlite:///./_migration_check.db" alembic upgrade head
DATABASE_URL="sqlite:///./_migration_check.db" alembic downgrade -1
rm -f ./_migration_check.db
```
Expected: both commands exit 0, no traceback. If `upgrade head` fails, fix the migration before continuing — do not proceed to Task 2 with an unverified migration.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/job_state.py backend/app/models/__init__.py backend/migrations/versions/0008_job_states.py
git commit -m "feat(backend): JobState model + migration 0008"
```

---

### Task 2: `app/core/job_state.py`

**Files:**
- Create: `backend/app/core/job_state.py`
- Test: `backend/tests/test_job_state.py`

**Interfaces:**
- Consumes: `JobState` (Task 1), `Job` (existing).
- Produces: `get_state(db, user_id, job_id) -> str | None`, `set_state(db, user_id, job_id, state) -> JobState`, `clear_state(db, user_id, job_id) -> None`, `list_saved(db, user_id) -> list[Job]`, `hidden_job_ids(db, user_id) -> set[str]`, `state_for_jobs(db, user_id, job_ids) -> dict[str, str]` — all consumed by Task 3's `jobs.py` extensions and Task 4's router.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_state.py
import uuid

from app.core.job_state import clear_state, get_state, hidden_job_ids, list_saved, set_state, state_for_jobs
from app.models.job import Job
from app.models.job_state import JobState
from app.models.user import User, UserRole


def _user(email="a@example.com"):
    return User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="A", role=UserRole.USER)


def _job(external_id="1"):
    return Job(
        source="adzuna", external_id=external_id, title="Engineer", company="Acme", location="London",
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{external_id}",
    )


def test_get_state_returns_none_when_no_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    assert get_state(db_session, user.id, job.id) is None


def test_set_state_then_get_state_round_trips(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    assert get_state(db_session, user.id, job.id) == "saved"


def test_setting_hidden_overwrites_saved_not_a_second_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    set_state(db_session, user.id, job.id, "hidden")
    assert get_state(db_session, user.id, job.id) == "hidden"
    assert db_session.query(JobState).count() == 1


def test_setting_saved_overwrites_hidden(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "hidden")
    set_state(db_session, user.id, job.id, "saved")
    assert get_state(db_session, user.id, job.id) == "saved"


def test_clear_state_removes_the_row(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    set_state(db_session, user.id, job.id, "saved")
    clear_state(db_session, user.id, job.id)
    assert get_state(db_session, user.id, job.id) is None
    assert db_session.query(JobState).count() == 0


def test_clear_state_is_a_noop_when_absent(db_session):
    user = _user()
    job = _job()
    db_session.add_all([user, job])
    db_session.commit()

    clear_state(db_session, user.id, job.id)  # must not raise
    assert get_state(db_session, user.id, job.id) is None


def test_list_saved_returns_only_saved_rows(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    saved = list_saved(db_session, user.id)
    assert [j.id for j in saved] == [job1.id]


def test_list_saved_most_recently_saved_first(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "saved")

    saved = list_saved(db_session, user.id)
    assert [j.id for j in saved] == [job2.id, job1.id]


def test_hidden_job_ids_returns_only_hidden(db_session):
    user = _user()
    job1, job2 = _job("1"), _job("2")
    db_session.add_all([user, job1, job2])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    assert hidden_job_ids(db_session, user.id) == {job2.id}


def test_state_for_jobs_batch_lookup_omits_jobs_with_no_row(db_session):
    user = _user()
    job1, job2, job3 = _job("1"), _job("2"), _job("3")
    db_session.add_all([user, job1, job2, job3])
    db_session.commit()

    set_state(db_session, user.id, job1.id, "saved")
    set_state(db_session, user.id, job2.id, "hidden")

    result = state_for_jobs(db_session, user.id, [job1.id, job2.id, job3.id])
    assert result == {job1.id: "saved", job2.id: "hidden"}


def test_state_for_jobs_empty_list_returns_empty_dict_without_querying(db_session):
    user = _user()
    db_session.add(user)
    db_session.commit()

    assert state_for_jobs(db_session, user.id, []) == {}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_state.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.job_state'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/core/job_state.py
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.job_state import JobState


def get_state(db: Session, user_id: str, job_id: str) -> str | None:
    return db.scalar(select(JobState.state).where(JobState.user_id == user_id, JobState.job_id == job_id))


def set_state(db: Session, user_id: str, job_id: str, state: str) -> JobState:
    """Upserts on the unique (user_id, job_id) pair — save and hide are
    mutually exclusive, so setting one while the other is stored overwrites
    the existing row's `state` rather than adding a second row."""
    existing = db.scalar(select(JobState).where(JobState.user_id == user_id, JobState.job_id == job_id))
    if existing is not None:
        existing.state = state
    else:
        existing = JobState(user_id=user_id, job_id=job_id, state=state)
        db.add(existing)
    db.commit()
    db.refresh(existing)
    return existing


def clear_state(db: Session, user_id: str, job_id: str) -> None:
    existing = db.scalar(select(JobState).where(JobState.user_id == user_id, JobState.job_id == job_id))
    if existing is not None:
        db.delete(existing)
        db.commit()


def list_saved(db: Session, user_id: str) -> list[Job]:
    return list(
        db.scalars(
            select(Job)
            .join(JobState, JobState.job_id == Job.id)
            .where(JobState.user_id == user_id, JobState.state == "saved")
            .order_by(JobState.updated_at.desc())
        ).all()
    )


def hidden_job_ids(db: Session, user_id: str) -> set[str]:
    return set(
        db.scalars(select(JobState.job_id).where(JobState.user_id == user_id, JobState.state == "hidden")).all()
    )


def state_for_jobs(db: Session, user_id: str, job_ids: list[str]) -> dict[str, str]:
    """One batch query so a caller annotating a page of results doesn't run
    N queries — one per job — to look up each one's state."""
    if not job_ids:
        return {}
    rows = db.execute(
        select(JobState.job_id, JobState.state).where(JobState.user_id == user_id, JobState.job_id.in_(job_ids))
    ).all()
    return {job_id: state for job_id, state in rows}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_state.py -v`
Expected: PASS (all 11 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/job_state.py backend/tests/test_job_state.py
git commit -m "feat(backend): job_state core module (save/hide logic)"
```

---

### Task 3: Extend `app/api/jobs.py` — hidden exclusion, `state` field, canonical-aware match

**Files:**
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/tests/test_jobs_search_route.py`
- Modify: `backend/tests/test_jobs_match_route.py`

**Interfaces:**
- Consumes: `app.core.job_state.{hidden_job_ids, state_for_jobs}` (Task 2).
- Produces: `_serialize(job, source_count, state=None)` — the 3-arg form Task 4's router imports.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_jobs_search_route.py` (existing file — add after the last function):

```python
def test_search_excludes_jobs_hidden_by_the_caller(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "hidden")

    resp2 = client.get("/api/jobs/search")
    assert resp2.json()["data"]["jobs"] == []


def test_search_hidden_job_still_visible_to_another_user(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "hidden")

    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(other.id))

    resp2 = client.get("/api/jobs/search")
    assert len(resp2.json()["data"]["jobs"]) == 1


def test_search_result_state_field_reflects_saved(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "saved")

    resp2 = client.get("/api/jobs/search")
    assert resp2.json()["data"]["jobs"][0]["state"] == "saved"


def test_search_result_state_field_is_none_by_default(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    assert resp.json()["data"]["jobs"][0]["state"] is None
```

`test_jobs_search_route.py` already imports `uuid`, `User`, `UserRole` at the top — no new imports needed there.

Append to `backend/tests/test_jobs_match_route.py` (existing file — add after the last function):

```python
def test_match_on_duplicates_id_resolves_and_reuses_canonical_analysis(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="h@example.com", password_hash="x", full_name="H", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1")
    duplicate.duplicate_of_job_id = canonical.id
    db_session.add(duplicate)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{duplicate.id}/match")
    assert resp.status_code == 200
    assert fake_llm.call_count == 1

    db_session.refresh(canonical)
    assert canonical.analysis is not None
    db_session.refresh(duplicate)
    assert duplicate.analysis is None  # cached on the canonical, not the duplicate hit directly

    resp2 = client.get(f"/api/jobs/{canonical.id}/match")
    assert resp2.status_code == 200
    assert fake_llm.call_count == 1  # reused, not re-analyzed
```

`test_jobs_match_route.py` already imports `uuid`, `User`, `UserRole`, `Resume` at the top — no new imports needed there.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs_search_route.py tests/test_jobs_match_route.py -v`
Expected: the 4 new search tests FAIL on `assert resp2.json()["data"]["jobs"] == []` / KeyError `"state"` (not yet excluded/annotated); the new match test FAILS on `assert duplicate.analysis is None` (currently the duplicate gets its own analysis, not the canonical's).

- [ ] **Step 3: Update `_serialize` to accept and emit `state`**

In `backend/app/api/jobs.py`, change the `_serialize` signature and add the new field (insert after `"last_seen_at"`):

```python
def _serialize(job: Job, source_count: int, state: str | None = None) -> dict:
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
        "experience_level": job.experience_level,
        "source_count": source_count,
        "first_seen_at": job.first_seen_at.isoformat(),
        "last_seen_at": job.last_seen_at.isoformat(),
        "state": state,
    }
```

- [ ] **Step 4: Exclude hidden jobs + annotate `state` in `search_jobs`**

Add the import:

```python
from app.core.job_state import hidden_job_ids, state_for_jobs
```

Replace the canonical-collapse block and the `return` in `search_jobs` with:

```python
    hidden_ids = hidden_job_ids(db, current_user.id)

    # Resolve every result to its canonical job and collapse to unique
    # canonicals, preserving first-appearance order — a page can otherwise
    # show the same canonical job twice if two of its duplicates both
    # appear in one search's raw results. total_results/page stay Adzuna's
    # own corpus-wide numbers, unaffected by this display-level collapse.
    # Hidden exclusion is scoped to current_user only — another user's
    # search over the same shared `jobs` table is unaffected.
    canonical_jobs: list[Job] = []
    seen_ids: set[str] = set()
    for job in jobs:
        canonical = resolve_canonical(db, job)
        if canonical.id in hidden_ids:
            continue
        if canonical.id not in seen_ids:
            seen_ids.add(canonical.id)
            canonical_jobs.append(canonical)

    states = state_for_jobs(db, current_user.id, [job.id for job in canonical_jobs])

    return {
        "data": {
            "jobs": [_serialize(job, count_sources(db, job.id), states.get(job.id)) for job in canonical_jobs],
            "total_results": result.total_results,
            "page": result.page,
        },
        "error": None,
    }
```

- [ ] **Step 5: Resolve to canonical before caching in `match_job`**

In `match_job`, right after the existing 404 check, add one line:

```python
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    job = resolve_canonical(db, job)
```

(`resolve_canonical` is already imported at the top of the file from Spec 3 — no new import needed.)

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_jobs_search_route.py tests/test_jobs_match_route.py -v`
Expected: PASS (all tests, old and new)

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v`
Expected: PASS (Task 4's tests aren't written yet if executing strictly in plan order — that's fine, this just confirms nothing here broke Tasks 1-2).

- [ ] **Step 8: Commit**

```bash
git add backend/app/api/jobs.py backend/tests/test_jobs_search_route.py backend/tests/test_jobs_match_route.py
git commit -m "feat(backend): exclude hidden jobs + annotate state in search, resolve canonical in match"
```

---

### Task 4: `app/schemas/job_state.py` + `app/api/job_states.py` router

**Files:**
- Create: `backend/app/schemas/job_state.py`
- Create: `backend/app/api/job_states.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_job_states_route.py`

**Interfaces:**
- Consumes: `app.core.job_state.*` (Task 2), `app.core.job_dedup.{resolve_canonical, count_sources}` (existing), `app.api.jobs._serialize` — the 3-argument form Task 3 introduces.
- Produces: `GET /api/jobs/{job_id}`, `PUT /api/jobs/{job_id}/state`, `DELETE /api/jobs/{job_id}/state`, `GET /api/jobs/saved` — Task 5's frontend proxies call these by path.

- [ ] **Step 1: Write the schema**

```python
# backend/app/schemas/job_state.py
from typing import Literal

from pydantic import BaseModel


class JobStateUpdate(BaseModel):
    state: Literal["saved", "hidden"]
```

- [ ] **Step 2: Write the failing tests**

```python
# backend/tests/test_job_states_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_states import router as job_states_router
from app.core.job_state import set_state
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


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
    app.include_router(job_states_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)

    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_put_state_saves_a_job(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["state"] == "saved"


def test_put_state_without_csrf_header_is_rejected(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"})
    assert resp.status_code == 403


def test_put_state_rejects_invalid_state_value(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "archived"}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_put_state_404s_for_unknown_job(app_client):
    client, user, db_session = app_client
    resp = client.put(f"/api/jobs/{uuid.uuid4()}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_delete_state_clears_it(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    resp = client.delete(f"/api/jobs/{job.id}/state", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["state"] is None


def test_delete_state_without_csrf_header_is_rejected(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.delete(f"/api/jobs/{job.id}/state")
    assert resp.status_code == 403


def test_get_saved_scoped_to_caller_only(app_client):
    client, user, db_session = app_client
    other_user = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(other_user)
    job = _job()
    db_session.add(job)
    db_session.commit()

    set_state(db_session, other_user.id, job.id, "saved")

    resp = client.get("/api/jobs/saved")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_get_saved_returns_the_callers_saved_jobs(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)

    resp = client.get("/api/jobs/saved")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body) == 1
    assert body[0]["id"] == job.id
    assert body[0]["state"] == "saved"


def test_get_job_detail_404s_for_unknown_job(app_client):
    client, user, db_session = app_client
    resp = client.get(f"/api/jobs/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_get_job_detail_resolves_duplicate_id_to_canonical(app_client):
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    resp = client.get(f"/api/jobs/{duplicate.id}")
    assert resp.status_code == 200
    assert resp.json()["data"]["id"] == canonical.id


def test_get_job_detail_includes_callers_state(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "hidden"}, headers=CSRF_HEADERS)

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.json()["data"]["state"] == "hidden"


def test_get_job_detail_state_is_none_when_never_decided(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.json()["data"]["state"] is None


def test_job_detail_route_requires_authentication(app_client):
    client, user, db_session = app_client
    client.cookies.clear()
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.status_code == 401
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_job_states_route.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.job_states'`

- [ ] **Step 4: Write the router**

```python
# backend/app/api/job_states.py
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.jobs import _serialize
from app.core.deps import get_current_user, require_csrf_header
from app.core.job_dedup import count_sources, resolve_canonical
from app.core.job_state import clear_state, get_state, list_saved, set_state
from app.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job_state import JobStateUpdate

router = APIRouter()


# NOTE: /saved MUST be declared before /{job_id} — FastAPI matches routes in
# declaration order, and /{job_id} is a catch-all path param that would
# otherwise swallow "/saved" as job_id="saved" (same gotcha resume_versions.py
# solves for /compare vs /{version_id}).
@router.get("/saved")
def get_saved_jobs(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    jobs = list_saved(db, current_user.id)
    return {"data": [_serialize(job, count_sources(db, job.id), "saved") for job in jobs], "error": None}


@router.get("/{job_id}")
def get_job_detail(job_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    state = get_state(db, current_user.id, canonical.id)
    return {"data": _serialize(canonical, count_sources(db, canonical.id), state), "error": None}


@router.put("/{job_id}/state", dependencies=[Depends(require_csrf_header)])
def put_job_state(
    job_id: str,
    payload: JobStateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    set_state(db, current_user.id, canonical.id, payload.state)
    return {"data": {"state": payload.state}, "error": None}


@router.delete("/{job_id}/state", dependencies=[Depends(require_csrf_header)])
def delete_job_state(job_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    clear_state(db, current_user.id, canonical.id)
    return {"data": {"state": None}, "error": None}
```

- [ ] **Step 5: Wire the router into `main.py`**

In `backend/app/main.py`, change the import line:

```python
from app.api import admin, auth, job_descriptions, job_states, jobs, profile, resume, resume_versions
```

Add, directly after the existing `jobs.router` include line — **order matters**: `jobs.router`'s literal `GET /search` must be registered before `job_states.router`'s catch-all `GET /{job_id}`, or a request to `/api/jobs/search` would incorrectly match `job_states`'s `{job_id}` param first:

```python
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
# job_states MUST be included after jobs — its GET /{job_id} is a catch-all
# that would otherwise swallow jobs.router's literal GET /search.
app.include_router(job_states.router, prefix="/api/jobs", tags=["job-states"])
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_job_states_route.py -v`
Expected: PASS (all 14 tests)

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v`
Expected: PASS (all tests across every task so far)

- [ ] **Step 8: Commit**

```bash
git add backend/app/schemas/job_state.py backend/app/api/job_states.py backend/app/main.py backend/tests/test_job_states_route.py
git commit -m "feat(backend): job detail + save/hide routes (GET /{id}, GET /saved, PUT/DELETE /{id}/state)"
```

---

### Task 5: Frontend types + API proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts`
- Create: `frontend/src/app/api/jobs/search/route.ts`
- Create: `frontend/src/app/api/jobs/[id]/route.ts`
- Create: `frontend/src/app/api/jobs/[id]/match/route.ts`
- Create: `frontend/src/app/api/jobs/[id]/state/route.ts`
- Create: `frontend/src/app/api/jobs/saved/route.ts`

**Interfaces:**
- Consumes: `ApiEnvelope<T>`, `MatchResult` (existing, `frontend/src/lib/types.ts` — job match reuses `MatchResult` unchanged, since `compute_job_match`'s categories are still a flat `Record<string, number>`, just with 2 extra keys).
- Produces: `JobState`, `JobSummary`, `JobSearchResponse` types — every later frontend task imports these from `@/lib/types`.

- [ ] **Step 1: Add the new types**

In `frontend/src/lib/types.ts`, append at the end of the file:

```typescript
export type JobState = "saved" | "hidden" | null;

export type JobSummary = {
  id: string;
  source: string;
  external_id: string;
  title: string;
  company: string;
  location: string;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  employment_type: string | null;
  description: string;
  requirements: string[];
  skills: string[];
  url: string;
  posted_at: string | null;
  remote_type: string | null;
  experience_level: string | null;
  source_count: number;
  first_seen_at: string;
  last_seen_at: string;
  state: JobState;
};

export type JobSearchResponse = {
  jobs: JobSummary[];
  total_results: number;
  page: number;
};
```

- [ ] **Step 2: Write the proxy routes**

```typescript
// frontend/src/app/api/jobs/search/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search; // includes leading "?a=...&b=..."
  return proxyToBackend(`/api/jobs/search${query}`, request);
}
```

```typescript
// frontend/src/app/api/jobs/[id]/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}`, request);
}
```

```typescript
// frontend/src/app/api/jobs/[id]/match/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}/match`, request);
}
```

```typescript
// frontend/src/app/api/jobs/[id]/state/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function PUT(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}/state`, request, { csrf: true });
}

export async function DELETE(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}/state`, request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/jobs/saved/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/jobs/saved", request);
}
```

- [ ] **Step 3: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean, no TypeScript errors. (These routes have no callers yet — this just confirms they type-check and Next.js's route-file conventions are satisfied.)

- [ ] **Step 4: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/app/api/jobs
git commit -m "feat(frontend): job types + API proxy routes"
```

---

### Task 6: `<SaveHideButtons>` + `<JobCard>`

**Files:**
- Create: `frontend/src/components/jobs/SaveHideButtons.tsx`
- Create: `frontend/src/components/jobs/JobCard.tsx`

**Interfaces:**
- Consumes: `JobSummary`, `JobState` (Task 5), `Button`, `Card`/`CardContent` (existing `@/components/ui`).
- Produces: `<SaveHideButtons jobId state onStateChange? />` — reused directly by Task 9's detail page. `<JobCard job onStateChange? />` — reused by Task 8's dashboard and Task 10's saved list.

- [ ] **Step 1: Write `SaveHideButtons`**

```tsx
// frontend/src/components/jobs/SaveHideButtons.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobState } from "@/lib/types";

/**
 * Shared save/hide control, used standalone on the detail page and wrapped
 * inside <JobCard> on the dashboard/saved list. Optimistic: flips local
 * state immediately, rolls back on a failed request. `onStateChange` lets
 * a parent list remove the card from view (e.g. hiding a job on the
 * dashboard, or un-saving one on the saved list) — see JobCard/JobDashboardResults/SavedJobsList.
 */
export function SaveHideButtons({
  jobId,
  initialState,
  onStateChange,
}: {
  jobId: string;
  initialState: JobState;
  onStateChange?: (state: JobState) => void;
}) {
  const [state, setState] = useState<JobState>(initialState);
  const [pending, setPending] = useState(false);

  async function applyState(next: JobState) {
    const previous = state;
    setState(next);
    setPending(true);
    try {
      const res =
        next === null
          ? await fetch(`/api/jobs/${jobId}/state`, { method: "DELETE" })
          : await fetch(`/api/jobs/${jobId}/state`, {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ state: next }),
            });
      if (!res.ok) {
        setState(previous);
        return;
      }
      onStateChange?.(next);
    } catch {
      setState(previous);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex items-center gap-2">
      <Button
        variant={state === "saved" ? "default" : "outline"}
        size="sm"
        disabled={pending}
        onClick={() => applyState(state === "saved" ? null : "saved")}
      >
        {state === "saved" ? "Saved" : "Save"}
      </Button>
      <Button variant="outline" size="sm" disabled={pending} onClick={() => applyState("hidden")}>
        Hide
      </Button>
    </div>
  );
}
```

- [ ] **Step 2: Write `JobCard`**

```tsx
// frontend/src/components/jobs/JobCard.tsx
import Link from "next/link";

import { SaveHideButtons } from "@/components/jobs/SaveHideButtons";
import { Card, CardContent } from "@/components/ui/card";
import type { JobState, JobSummary } from "@/lib/types";

const REMOTE_LABELS: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", on_site: "On-site" };

function formatSalary(job: JobSummary): string | null {
  if (job.salary_min == null && job.salary_max == null) return null;
  const currency = job.currency ?? "";
  const min = job.salary_min != null ? Math.round(job.salary_min).toLocaleString() : null;
  const max = job.salary_max != null ? Math.round(job.salary_max).toLocaleString() : null;
  if (min && max) return `${currency}${min} – ${currency}${max}`;
  return `${currency}${min ?? max}`;
}

export function JobCard({ job, onStateChange }: { job: JobSummary; onStateChange?: (state: JobState) => void }) {
  const salary = formatSalary(job);

  return (
    <Card>
      <CardContent className="flex flex-col gap-2">
        <div className="flex items-start justify-between gap-4">
          <div>
            <Link href={`/jobs/${job.id}`} className="text-sm font-medium hover:underline">
              {job.title}
            </Link>
            <p className="text-xs text-muted-foreground">
              {job.company} — {job.location}
            </p>
          </div>
          {job.source_count > 1 && (
            <span className="shrink-0 rounded-full border border-border/60 px-2 py-0.5 text-xs text-muted-foreground">
              Available on {job.source_count} sources
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
          {job.remote_type && <span>{REMOTE_LABELS[job.remote_type] ?? job.remote_type}</span>}
          {salary && <span>{salary}</span>}
          {job.experience_level && <span className="capitalize">{job.experience_level}</span>}
          {job.posted_at && <span>{new Date(job.posted_at).toLocaleDateString()}</span>}
          <span className="capitalize">{job.source}</span>
        </div>

        <div className="mt-2">
          <SaveHideButtons jobId={job.id} initialState={job.state} onStateChange={onStateChange} />
        </div>
      </CardContent>
    </Card>
  );
}
```

- [ ] **Step 3: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/jobs/SaveHideButtons.tsx frontend/src/components/jobs/JobCard.tsx
git commit -m "feat(frontend): SaveHideButtons + JobCard components"
```

---

### Task 7: `src/lib/jobFilters.ts` + `<JobFilters>`

**Files:**
- Create: `frontend/src/lib/jobFilters.ts`
- Test: `frontend/src/lib/jobFilters.test.ts`
- Create: `frontend/src/components/jobs/JobFilters.tsx`

**Interfaces:**
- Consumes: `Button`, `Input`, `Label` (existing `@/components/ui`).
- Produces: `JobFilterState`, `DEFAULT_JOB_FILTERS`, `parseJobFilters`, `jobFiltersToQueryString` — Task 8's dashboard page and `<JobFilters>` both use these. `<JobFilters initialFilters />` — used by Task 8's page only.

- [ ] **Step 1: Write the failing tests**

```typescript
// frontend/src/lib/jobFilters.test.ts
import { describe, expect, it } from "vitest";

import { DEFAULT_JOB_FILTERS, jobFiltersToQueryString, parseJobFilters } from "./jobFilters";

describe("parseJobFilters", () => {
  it("defaults country to gb when absent", () => {
    const filters = parseJobFilters({});
    expect(filters.country).toBe("gb");
  });

  it("reads single-value fields", () => {
    const filters = parseJobFilters({ keywords: "Data Scientist", location: "London", salary_min: "40000" });
    expect(filters.keywords).toBe("Data Scientist");
    expect(filters.location).toBe("London");
    expect(filters.salary_min).toBe("40000");
  });

  it("reads repeated job_type values as an array", () => {
    const filters = parseJobFilters({ job_type: ["full_time", "contract"] });
    expect(filters.job_type).toEqual(["full_time", "contract"]);
  });

  it("wraps a single job_type value into a one-item array", () => {
    const filters = parseJobFilters({ job_type: "full_time" });
    expect(filters.job_type).toEqual(["full_time"]);
  });

  it("returns defaults for every field when given an empty object", () => {
    expect(parseJobFilters({})).toEqual(DEFAULT_JOB_FILTERS);
  });
});

describe("jobFiltersToQueryString", () => {
  it("omits empty fields", () => {
    expect(jobFiltersToQueryString(DEFAULT_JOB_FILTERS)).toBe("country=gb");
  });

  it("includes trimmed non-empty fields", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, keywords: "  Data Scientist  " });
    expect(qs).toContain("keywords=Data+Scientist");
  });

  it("appends repeated job_type params", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, job_type: ["full_time", "contract"] });
    const params = new URLSearchParams(qs);
    expect(params.getAll("job_type")).toEqual(["full_time", "contract"]);
  });

  it("omits an empty job_type entry", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, job_type: ["full_time", "  "] });
    const params = new URLSearchParams(qs);
    expect(params.getAll("job_type")).toEqual(["full_time"]);
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run (from `frontend/`): `npm test -- src/lib/jobFilters.test.ts`
Expected: FAIL — `Cannot find module './jobFilters'`

- [ ] **Step 3: Write the implementation**

```typescript
// frontend/src/lib/jobFilters.ts
export type JobFilterState = {
  keywords: string;
  location: string;
  country: string;
  salary_min: string;
  salary_max: string;
  job_type: string[];
  posted_within_days: string;
};

export const DEFAULT_JOB_FILTERS: JobFilterState = {
  keywords: "",
  location: "",
  country: "gb",
  salary_min: "",
  salary_max: "",
  job_type: [],
  posted_within_days: "",
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

function allValues(value: string | string[] | undefined): string[] {
  if (value === undefined) return [];
  return Array.isArray(value) ? value : [value];
}

/**
 * Parses a Next.js server-component `searchParams` object back into filter
 * form state. Used both to hydrate <JobFilters> on load and to build the
 * backend query string for the initial server-rendered fetch.
 */
export function parseJobFilters(searchParams: Record<string, string | string[] | undefined>): JobFilterState {
  return {
    keywords: firstValue(searchParams.keywords),
    location: firstValue(searchParams.location),
    country: firstValue(searchParams.country) || DEFAULT_JOB_FILTERS.country,
    salary_min: firstValue(searchParams.salary_min),
    salary_max: firstValue(searchParams.salary_max),
    job_type: allValues(searchParams.job_type),
    posted_within_days: firstValue(searchParams.posted_within_days),
  };
}

/**
 * Builds a backend-ready query string (no leading "?") from filter state,
 * omitting any field left empty — matches what `GET /api/jobs/search`
 * accepts (`app/schemas/job.py`'s `JobSearchParams`).
 */
export function jobFiltersToQueryString(filters: JobFilterState): string {
  const params = new URLSearchParams();
  if (filters.keywords.trim()) params.set("keywords", filters.keywords.trim());
  if (filters.location.trim()) params.set("location", filters.location.trim());
  if (filters.country.trim()) params.set("country", filters.country.trim());
  if (filters.salary_min.trim()) params.set("salary_min", filters.salary_min.trim());
  if (filters.salary_max.trim()) params.set("salary_max", filters.salary_max.trim());
  for (const type of filters.job_type) {
    if (type.trim()) params.append("job_type", type.trim());
  }
  if (filters.posted_within_days.trim()) params.set("posted_within_days", filters.posted_within_days.trim());
  return params.toString();
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run (from `frontend/`): `npm test -- src/lib/jobFilters.test.ts`
Expected: PASS (all 9 tests)

- [ ] **Step 5: Write `<JobFilters>`**

```tsx
// frontend/src/components/jobs/JobFilters.tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { jobFiltersToQueryString, type JobFilterState } from "@/lib/jobFilters";

const JOB_TYPES = [
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
  { value: "permanent", label: "Permanent" },
];

export function JobFilters({ initialFilters }: { initialFilters: JobFilterState }) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: JobFilterState) {
    setFilters(next);
    const qs = jobFiltersToQueryString(next);
    router.push(`/jobs${qs ? `?${qs}` : ""}`);
  }

  function toggleJobType(value: string) {
    const job_type = filters.job_type.includes(value)
      ? filters.job_type.filter((t) => t !== value)
      : [...filters.job_type, value];
    apply({ ...filters, job_type });
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        apply(filters);
      }}
      className="flex flex-col gap-4 rounded-xl border border-border/60 p-6"
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-keywords">Keywords</Label>
          <Input
            id="jf-keywords"
            value={filters.keywords}
            onChange={(event) => setFilters({ ...filters, keywords: event.target.value })}
            placeholder="e.g. Data Scientist"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-location">Location</Label>
          <Input
            id="jf-location"
            value={filters.location}
            onChange={(event) => setFilters({ ...filters, location: event.target.value })}
            placeholder="e.g. London"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-salary-min">Min salary</Label>
          <Input
            id="jf-salary-min"
            type="number"
            value={filters.salary_min}
            onChange={(event) => setFilters({ ...filters, salary_min: event.target.value })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-salary-max">Max salary</Label>
          <Input
            id="jf-salary-max"
            type="number"
            value={filters.salary_max}
            onChange={(event) => setFilters({ ...filters, salary_max: event.target.value })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-posted">Posted within (days)</Label>
          <Input
            id="jf-posted"
            type="number"
            value={filters.posted_within_days}
            onChange={(event) => setFilters({ ...filters, posted_within_days: event.target.value })}
          />
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {JOB_TYPES.map((type) => (
          <Button
            key={type.value}
            type="button"
            variant={filters.job_type.includes(type.value) ? "default" : "outline"}
            size="sm"
            onClick={() => toggleJobType(type.value)}
          >
            {type.label}
          </Button>
        ))}
      </div>

      <Button type="submit" className="w-fit">
        Search
      </Button>
    </form>
  );
}
```

- [ ] **Step 6: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib/jobFilters.ts frontend/src/lib/jobFilters.test.ts frontend/src/components/jobs/JobFilters.tsx
git commit -m "feat(frontend): job filters (pure query builder + form)"
```

---

### Task 8: `/jobs` dashboard page

**Files:**
- Create: `frontend/src/components/jobs/JobDashboardResults.tsx`
- Create: `frontend/src/app/(app)/jobs/page.tsx`

**Interfaces:**
- Consumes: `JobCard` (Task 6), `JobFilters`, `parseJobFilters`/`jobFiltersToQueryString` (Task 7), `serverGet` (existing `@/lib/api`), `JobSearchResponse`/`JobSummary`/`JobState` (Task 5).
- Produces: the `/jobs` route.

- [ ] **Step 1: Write `JobDashboardResults`**

```tsx
// frontend/src/components/jobs/JobDashboardResults.tsx
"use client";

import { useMemo, useState } from "react";

import { JobCard } from "@/components/jobs/JobCard";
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
export function JobDashboardResults({ initialJobs }: { initialJobs: JobSummary[] }) {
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

- [ ] **Step 2: Write the page**

```tsx
// frontend/src/app/(app)/jobs/page.tsx
import { JobDashboardResults } from "@/components/jobs/JobDashboardResults";
import { JobFilters } from "@/components/jobs/JobFilters";
import { serverGet } from "@/lib/api";
import { jobFiltersToQueryString, parseJobFilters } from "@/lib/jobFilters";
import type { JobSearchResponse } from "@/lib/types";

export default async function JobsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseJobFilters(sp);
  const qs = jobFiltersToQueryString(filters);
  const { body } = await serverGet<JobSearchResponse>(`/api/jobs/search${qs ? `?${qs}` : ""}`);
  const jobs = body.data?.jobs ?? [];

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Find Jobs</h1>
      <JobFilters initialFilters={filters} />
      <div className="mt-8">
        <JobDashboardResults initialJobs={jobs} />
      </div>
    </main>
  );
}
```

- [ ] **Step 3: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/jobs/JobDashboardResults.tsx "frontend/src/app/(app)/jobs/page.tsx"
git commit -m "feat(frontend): /jobs results dashboard"
```

---

### Task 9: `/jobs/[id]` detail page

**Files:**
- Create: `frontend/src/components/jobs/JobMatchPanel.tsx`
- Create: `frontend/src/components/jobs/TailorResumeButton.tsx`
- Create: `frontend/src/app/(app)/jobs/[id]/page.tsx`

**Interfaces:**
- Consumes: `SaveHideButtons` (Task 6), `serverGet` (existing), `JobSummary` (Task 5), `MatchResult` (existing type, reused for job match).
- Produces: the `/jobs/[id]` route.

- [ ] **Step 1: Write `JobMatchPanel`**

```tsx
// frontend/src/components/jobs/JobMatchPanel.tsx
"use client";

import { useEffect, useState } from "react";

import type { MatchResult } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  skills: "Skills",
  experience: "Experience",
  education: "Education",
  technology: "Technology",
  keywords: "Keywords",
  responsibilities: "Responsibilities",
  ats_compatibility: "ATS Compatibility",
  location: "Location",
  salary: "Salary",
};

const STATUS_LABELS = { strong: "Strongly matched", weak: "Weakly evidenced", missing: "Missing" } as const;

/**
 * Fetches the match score on mount (GET /api/jobs/{id}/match lazily
 * analyzes + caches on the backend, so there's no separate "analyze" step
 * the way job-descriptions' MatchPanel needs). Not blocking — renders
 * inline below the rest of the page's already-visible content.
 */
export function JobMatchPanel({ jobId }: { jobId: string }) {
  const [result, setResult] = useState<MatchResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function run() {
      try {
        const res = await fetch(`/api/jobs/${jobId}/match`);
        const body = await res.json().catch(() => null);
        if (cancelled) return;
        if (!res.ok) {
          setError(body?.error?.message ?? "Couldn't compute a match score");
          return;
        }
        setResult(body.data as MatchResult);
      } catch {
        if (!cancelled) setError("Couldn't reach the server — check your connection and try again");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    run();
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  if (loading) return <p className="mt-8 text-sm text-muted-foreground">Calculating match score...</p>;
  if (error) return <p className="mt-8 text-sm text-destructive">{error}</p>;
  if (!result) return null;

  const grouped = {
    strong: result.requirements.filter((r) => r.status === "strong"),
    weak: result.requirements.filter((r) => r.status === "weak"),
    missing: result.requirements.filter((r) => r.status === "missing"),
  };

  return (
    <div className="mt-8 flex flex-col gap-6 rounded-xl border border-border/60 p-6">
      <p className="text-3xl font-semibold">{result.overall_score}% Match</p>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Object.entries(result.categories).map(([key, value]) => (
          <div key={key} className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{CATEGORY_LABELS[key] ?? key}</span>
            <div className="h-1.5 w-full rounded-full bg-muted">
              <div className="h-1.5 rounded-full bg-primary" style={{ width: `${value}%` }} />
            </div>
            <span className="text-xs font-medium">{value}%</span>
          </div>
        ))}
      </div>

      {(["missing", "weak", "strong"] as const).map((status) =>
        grouped[status].length > 0 ? (
          <div key={status} className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">{STATUS_LABELS[status]}</span>
            <ul className="flex flex-wrap gap-1.5">
              {grouped[status].map((req, index) => (
                <li
                  key={`${req.text}-${index}`}
                  className="rounded-full border border-border/60 px-2.5 py-1 text-xs text-muted-foreground"
                >
                  {req.text}
                </li>
              ))}
            </ul>
          </div>
        ) : null
      )}
    </div>
  );
}
```

- [ ] **Step 2: Write `TailorResumeButton`**

```tsx
// frontend/src/components/jobs/TailorResumeButton.tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobSummary } from "@/lib/types";

/**
 * Bridges a Job into the existing Phase 2 tailor flow, which operates on a
 * JobDescription, not a Job. Creates one via the existing
 * POST /api/job-descriptions with {title, text: job.description} — no
 * `url`, so it's created with source="pasted" under the existing schema,
 * no backend change — then routes to the JD's detail page where the
 * tailor UI already lives.
 */
export function TailorResumeButton({ job }: { job: JobSummary }) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleClick() {
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/job-descriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: `${job.title} at ${job.company}`, text: job.description }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data?.id) {
        setError(body?.error?.message ?? "Couldn't start tailoring for this job");
        return;
      }
      router.push(`/job-descriptions/${body.data.id}`);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <Button onClick={handleClick} disabled={submitting}>
        {submitting ? "Preparing..." : "Tailor Resume"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
```

- [ ] **Step 3: Write the page**

```tsx
// frontend/src/app/(app)/jobs/[id]/page.tsx
import { ExternalLink } from "lucide-react";
import { notFound } from "next/navigation";

import { JobMatchPanel } from "@/components/jobs/JobMatchPanel";
import { SaveHideButtons } from "@/components/jobs/SaveHideButtons";
import { TailorResumeButton } from "@/components/jobs/TailorResumeButton";
import { serverGet } from "@/lib/api";
import type { JobSummary } from "@/lib/types";

const REMOTE_LABELS: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", on_site: "On-site" };

export default async function JobDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobSummary>(`/api/jobs/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const job = body.data;
  const salary =
    job.salary_min != null || job.salary_max != null
      ? `${job.currency ?? ""}${job.salary_min?.toLocaleString() ?? "?"} – ${job.currency ?? ""}${job.salary_max?.toLocaleString() ?? "?"}`
      : null;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{job.title}</h1>
          <p className="text-sm text-muted-foreground">
            {job.company} — {job.location}
            {job.source_count > 1 && ` — Available on ${job.source_count} sources`}
          </p>
          <div className="mt-2 flex flex-wrap gap-3 text-xs text-muted-foreground">
            {job.employment_type && <span className="capitalize">{job.employment_type}</span>}
            {job.remote_type && <span>{REMOTE_LABELS[job.remote_type] ?? job.remote_type}</span>}
            {salary && <span>{salary}</span>}
            {job.posted_at && <span>Posted {new Date(job.posted_at).toLocaleDateString()}</span>}
          </div>
        </div>
        <SaveHideButtons jobId={job.id} initialState={job.state} />
      </div>

      <JobMatchPanel jobId={job.id} />

      <div className="mt-8 flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Description</h2>
        <p className="whitespace-pre-wrap rounded-lg border border-border/60 p-6 text-sm">{job.description}</p>
      </div>

      <div className="mt-8 flex items-center gap-4">
        <TailorResumeButton job={job} />
        <a
          href={job.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline"
        >
          Open Original <ExternalLink className="size-3.5" />
        </a>
      </div>
    </main>
  );
}
```

- [ ] **Step 4: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/jobs/JobMatchPanel.tsx frontend/src/components/jobs/TailorResumeButton.tsx "frontend/src/app/(app)/jobs/[id]/page.tsx"
git commit -m "feat(frontend): /jobs/[id] detail page with match score + tailor bridge"
```

---

### Task 10: `/jobs/saved` page

**Files:**
- Create: `frontend/src/components/jobs/SavedJobsList.tsx`
- Create: `frontend/src/app/(app)/jobs/saved/page.tsx`

**Interfaces:**
- Consumes: `JobCard` (Task 6), `serverGet` (existing), `JobSummary`/`JobState` (Task 5).
- Produces: the `/jobs/saved` route.

- [ ] **Step 1: Write `SavedJobsList`**

```tsx
// frontend/src/components/jobs/SavedJobsList.tsx
"use client";

import { useState } from "react";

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
    <div className="flex flex-col gap-3">
      {jobs.map((job) => (
        <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
      ))}
    </div>
  );
}
```

- [ ] **Step 2: Write the page**

```tsx
// frontend/src/app/(app)/jobs/saved/page.tsx
import { SavedJobsList } from "@/components/jobs/SavedJobsList";
import { serverGet } from "@/lib/api";
import type { JobSummary } from "@/lib/types";

export default async function SavedJobsPage() {
  const { body } = await serverGet<JobSummary[]>("/api/jobs/saved");
  const jobs = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Saved Jobs</h1>
      <SavedJobsList initialJobs={jobs} />
    </main>
  );
}
```

- [ ] **Step 3: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/jobs/SavedJobsList.tsx "frontend/src/app/(app)/jobs/saved/page.tsx"
git commit -m "feat(frontend): /jobs/saved page"
```

---

### Task 11: Enable sidebar navigation

**Files:**
- Modify: `frontend/src/components/layout/Sidebar.tsx`

**Interfaces:**
- Consumes: nothing new.
- Produces: nothing new — pure config change, verified visually.

- [ ] **Step 1: Flip the two nav entries on and fix the saved-jobs path**

In `frontend/src/components/layout/Sidebar.tsx`, in the `NAV_ITEMS` array, change:

```typescript
  { label: "Find Jobs", href: "/jobs", enabled: false, icon: Search },
  { label: "Saved Jobs", href: "/saved-jobs", enabled: false, icon: Bookmark },
```

to:

```typescript
  { label: "Find Jobs", href: "/jobs", enabled: true, icon: Search },
  { label: "Saved Jobs", href: "/jobs/saved", enabled: true, icon: Bookmark },
```

- [ ] **Step 2: Verify the frontend still builds**

Run (from `frontend/`): `npm run build`
Expected: builds clean.

- [ ] **Step 3: Manually verify navigation**

Run (from `frontend/`): `npm run dev`, log in, confirm "Find Jobs" and "Saved Jobs" are clickable (no longer greyed out with a "Coming soon" tooltip) and route to `/jobs` and `/jobs/saved` respectively. Stop the dev server when done.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/layout/Sidebar.tsx
git commit -m "feat(frontend): enable Find Jobs / Saved Jobs sidebar navigation"
```

---

## Manual end-to-end verification (after all tasks land)

Not a task with its own commit — a final sanity pass before calling the spec done, same as every prior spec's closing step:

1. Start the backend (`uvicorn app.main:app --reload` from `backend/`) and frontend (`npm run dev` from `frontend/`) together.
2. Log in, go to **Find Jobs**, run a search, confirm cards render with Save/Hide, salary/remote/source_count where applicable.
3. Save a job, confirm the button shows "Saved"; open **Saved Jobs**, confirm it appears there.
4. Hide a job from the dashboard, confirm it disappears immediately and does not reappear on a fresh search.
5. Open a job's detail page, confirm the match score loads (requires a resume uploaded first — Phase 2), and the description/actions render.
6. Click **Tailor Resume** from the detail page, confirm it lands on `/job-descriptions/[id]` with the job's title/description already saved as a JD.
7. Click **Open Original**, confirm it opens `job.url` in a new tab.
8. Un-save a job from the saved list, confirm it's removed from view.
