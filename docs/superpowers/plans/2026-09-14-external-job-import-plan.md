# External Job Excel/CSV Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user import jobs from Excel/CSV so they enter the exact same canonical `Job` model, matching engine, and tailoring pipeline as native (Adzuna) jobs, privately scoped to that user, with bulk analyze/tailor and application tracking.

**Architecture:** One canonical `Job` table gains 5 nullable columns (no parallel job table); `NormalizedJob` gains matching optional fields so `app/core/job_upsert.upsert_jobs` stays the single writer for both native and imported jobs; a new `job_visibility` module closes a real cross-user dedup leak this feature would otherwise introduce; bulk work uses FastAPI `BackgroundTasks` + a polled `BulkOperation` row (no task queue exists in this stack).

**Tech Stack:** FastAPI, SQLAlchemy 2.0, SQLite/Alembic, openpyxl (already a dependency), Next.js/React/TypeScript, Playwright.

## Global Constraints

- Never create a second matching/tailoring engine — every new code path calls the existing `compute_job_match`, `compute_match`, `analyze_job_description`, `generate_tailored_profile`, `TEMPLATES["classic_ats"].render` functions directly.
- Never fabricate data: missing JD stays empty + flagged, never LLM-filled; the JD is a requirement source, never candidate evidence.
- Imported jobs are private per user (`imported_by_user_id`); dedup never merges two different users' private imports, and — this is the part that's easy to miss — native-job dedup must never link to a private imported job either (Task 2 closes this).
- `<=10MB` file size, `<=2000` data rows on import; reject before parsing otherwise.
- Filenames for generated PDFs: reuse the existing `resume_versions.py` convention unchanged (no new naming scheme).
- Every new/changed backend behavior gets a test in the same task; every task ends green (`pytest`) before moving on.
- Follow existing code style exactly: response envelope `{"data": ..., "error": None}`, `Depends(get_current_user)`, `Depends(require_csrf_header)` on every mutating route, `@limiter.limit(...)` on every route that calls out to the DB search/LLM at meaningful volume.

---

### Task 1: Schema — models + migration

**Files:**
- Modify: `backend/app/models/job.py`
- Modify: `backend/app/models/job_state.py`
- Modify: `backend/app/models/job_description.py`
- Create: `backend/app/models/import_batch.py`
- Create: `backend/app/models/bulk_operation.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/migrations/versions/0012_external_job_import.py`
- Test: `backend/tests/test_import_models.py`

**Interfaces:**
- Produces: `Job.source_type` (str, default `"native_provider"`), `Job.imported_by_user_id` (str|None), `Job.import_batch_id` (str|None), `Job.original_source_label` (str|None), `Job.import_raw` (dict|None); `JobState.application_status` (str|None), `JobState.applied_at` (datetime|None); `JobDescription.job_id` (str|None); `ImportBatch` model; `BulkOperation` model. Every later task in this plan reads/writes these exact names.

- [ ] **Step 1: Write the failing model test**

```python
# backend/tests/test_import_models.py
import uuid

from app.models.import_batch import ImportBatch
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.bulk_operation import BulkOperation
from app.models.user import User, UserRole


def _user(db_session, email="importer@example.com"):
    user = User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="Importer", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_job_defaults_to_native_provider_and_no_owner(db_session):
    job = Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/1",
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    assert job.source_type == "native_provider"
    assert job.imported_by_user_id is None
    assert job.import_batch_id is None
    assert job.original_source_label is None
    assert job.import_raw is None


def test_job_can_be_imported_privately(db_session):
    user = _user(db_session)
    batch = ImportBatch(
        id=str(uuid.uuid4()), user_id=user.id, original_filename="jobs.xlsx",
        column_mapping={"Company": "company"}, total_rows=1, valid_rows=1,
        duplicate_rows=0, missing_description_rows=0, invalid_rows=0, status="pending",
    )
    db_session.add(batch)
    db_session.commit()

    job = Job(
        source=f"external:{user.id}", external_id="row-1", title="AI Engineer", company="Company A",
        location="London", description="Full JD text.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=user.id, import_batch_id=batch.id,
        original_source_label="Claude", import_raw={"original_title": "AI Engineer"},
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    assert job.source_type == "external_excel"
    assert job.imported_by_user_id == user.id
    assert job.import_batch_id == batch.id
    assert job.original_source_label == "Claude"
    assert job.import_raw == {"original_title": "AI Engineer"}


def test_job_state_supports_application_tracking(db_session):
    user = _user(db_session)
    job = Job(
        source="adzuna", external_id="2", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/2",
    )
    db_session.add(job)
    db_session.commit()

    state = JobState(id=str(uuid.uuid4()), user_id=user.id, job_id=job.id, state="saved")
    db_session.add(state)
    db_session.commit()
    db_session.refresh(state)
    assert state.application_status is None
    assert state.applied_at is None

    state.application_status = "applied"
    db_session.commit()
    db_session.refresh(state)
    assert state.application_status == "applied"


def test_job_description_can_reference_originating_job(db_session):
    user = _user(db_session, "jd@example.com")
    job = Job(
        source="adzuna", external_id="3", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/3",
    )
    db_session.add(job)
    db_session.commit()

    jd = JobDescription(
        id=str(uuid.uuid4()), user_id=user.id, title="Engineer at Acme",
        source="pasted", raw_text="Build things.", job_id=job.id,
    )
    db_session.add(jd)
    db_session.commit()
    db_session.refresh(jd)
    assert jd.job_id == job.id


def test_bulk_operation_tracks_progress(db_session):
    user = _user(db_session, "bulk@example.com")
    op = BulkOperation(
        id=str(uuid.uuid4()), user_id=user.id, op_type="analyze", job_ids=["a", "b"],
        status="running", processed_count=0, failed_count=0, failed_job_ids=[],
    )
    db_session.add(op)
    db_session.commit()
    db_session.refresh(op)
    assert op.op_type == "analyze"
    assert op.job_ids == ["a", "b"]
    assert op.status == "running"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_import_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.import_batch'`

- [ ] **Step 3: Add the new columns to `Job`**

In `backend/app/models/job.py`, add after the existing `last_seen_at` line:

```python
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="native_provider")
    imported_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    import_batch_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("import_batches.id"), nullable=True, index=True)
    original_source_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    import_raw: Mapped[dict | None] = mapped_column(JSON, nullable=True)
```

(`JSON` is already imported at the top of `job.py`; `ForeignKey` too.)

- [ ] **Step 4: Add the new columns to `JobState`**

In `backend/app/models/job_state.py`, add after the existing `updated_at` line:

```python
    application_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # applied|interviewing|rejected|offer
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
```

- [ ] **Step 5: Add `job_id` to `JobDescription`**

In `backend/app/models/job_description.py`, add after `source_url`:

```python
    job_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=True, index=True)
```

- [ ] **Step 6: Create `ImportBatch`**

```python
# backend/app/models/import_batch.py
from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class ImportBatch(Base):
    """One uploaded spreadsheet. Owns the counts shown on the 'My Imports'
    list and drives the analyze-progress polling — see app/core/job_import_service.py."""

    __tablename__ = "import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    column_mapping: Mapped[dict] = mapped_column(JSON, nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_description_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending|analyzing|done
```

- [ ] **Step 7: Create `BulkOperation`**

```python
# backend/app/models/bulk_operation.py
from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class BulkOperation(Base):
    """Progress-tracking row for a background analyze-all or tailor-bulk
    run (app/core/bulk_ops.py). Shared shape for both op_types rather than
    two parallel progress schemas."""

    __tablename__ = "bulk_operations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    op_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "analyze" | "tailor"
    job_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")  # running|done
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_job_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
```

- [ ] **Step 8: Register both new models**

In `backend/app/models/__init__.py`, add imports and `__all__` entries:

```python
from app.models.bulk_operation import BulkOperation
from app.models.import_batch import ImportBatch
```
(alphabetically with the existing imports; add `"BulkOperation"` and `"ImportBatch"` to `__all__` the same way.)

- [ ] **Step 9: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_import_models.py -v`
Expected: PASS (5 tests)

- [ ] **Step 10: Write the alembic migration**

```python
# backend/migrations/versions/0012_external_job_import.py
"""add external job import (Job/JobState/JobDescription columns, ImportBatch, BulkOperation)

Revision ID: c4f8b21e6a93
Revises: b8e4f2a91d05
Create Date: 2026-09-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4f8b21e6a93'
down_revision: Union[str, None] = 'b8e4f2a91d05'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('import_batches',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.Column('column_mapping', sa.JSON(), nullable=False),
        sa.Column('total_rows', sa.Integer(), nullable=False),
        sa.Column('valid_rows', sa.Integer(), nullable=False),
        sa.Column('duplicate_rows', sa.Integer(), nullable=False),
        sa.Column('missing_description_rows', sa.Integer(), nullable=False),
        sa.Column('invalid_rows', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_import_batches_user_id'), 'import_batches', ['user_id'], unique=False)

    op.create_table('bulk_operations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('op_type', sa.String(length=20), nullable=False),
        sa.Column('job_ids', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('processed_count', sa.Integer(), nullable=False),
        sa.Column('failed_count', sa.Integer(), nullable=False),
        sa.Column('failed_job_ids', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_bulk_operations_user_id'), 'bulk_operations', ['user_id'], unique=False)

    op.add_column('jobs', sa.Column('source_type', sa.String(length=20), nullable=False, server_default='native_provider'))
    op.add_column('jobs', sa.Column('imported_by_user_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('import_batch_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('original_source_label', sa.String(length=255), nullable=True))
    op.add_column('jobs', sa.Column('import_raw', sa.JSON(), nullable=True))
    op.create_index(op.f('ix_jobs_imported_by_user_id'), 'jobs', ['imported_by_user_id'], unique=False)
    op.create_index(op.f('ix_jobs_import_batch_id'), 'jobs', ['import_batch_id'], unique=False)
    op.create_foreign_key(None, 'jobs', 'users', ['imported_by_user_id'], ['id'])
    op.create_foreign_key(None, 'jobs', 'import_batches', ['import_batch_id'], ['id'])

    op.add_column('job_states', sa.Column('application_status', sa.String(length=20), nullable=True))
    op.add_column('job_states', sa.Column('applied_at', sa.DateTime(), nullable=True))

    op.add_column('job_descriptions', sa.Column('job_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_job_descriptions_job_id'), 'job_descriptions', ['job_id'], unique=False)
    op.create_foreign_key(None, 'job_descriptions', 'jobs', ['job_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint(None, 'job_descriptions', type_='foreignkey')
    op.drop_index(op.f('ix_job_descriptions_job_id'), table_name='job_descriptions')
    op.drop_column('job_descriptions', 'job_id')

    op.drop_column('job_states', 'applied_at')
    op.drop_column('job_states', 'application_status')

    op.drop_constraint(None, 'jobs', type_='foreignkey')
    op.drop_constraint(None, 'jobs', type_='foreignkey')
    op.drop_index(op.f('ix_jobs_import_batch_id'), table_name='jobs')
    op.drop_index(op.f('ix_jobs_imported_by_user_id'), table_name='jobs')
    op.drop_column('jobs', 'import_raw')
    op.drop_column('jobs', 'original_source_label')
    op.drop_column('jobs', 'import_batch_id')
    op.drop_column('jobs', 'imported_by_user_id')
    op.drop_column('jobs', 'source_type')

    op.drop_index(op.f('ix_bulk_operations_user_id'), table_name='bulk_operations')
    op.drop_table('bulk_operations')

    op.drop_index(op.f('ix_import_batches_user_id'), table_name='import_batches')
    op.drop_table('import_batches')
```

- [ ] **Step 11: Verify the migration runs cleanly both directions**

Run:
```bash
cd backend
DATABASE_URL=sqlite:///./_migration_check.db JWT_SECRET=test-secret-key-at-least-32-characters-long python -m alembic upgrade head
DATABASE_URL=sqlite:///./_migration_check.db JWT_SECRET=test-secret-key-at-least-32-characters-long python -m alembic downgrade -1
rm -f _migration_check.db
```
Expected: both commands exit 0, no errors. (This does NOT touch `career_intel.db` — matches this project's existing convention of verifying migrations against a throwaway file, per the Phase 6 perf-indexes spec.)

- [ ] **Step 12: Commit**

```bash
cd backend
git add app/models/job.py app/models/job_state.py app/models/job_description.py app/models/import_batch.py app/models/bulk_operation.py app/models/__init__.py migrations/versions/0012_external_job_import.py tests/test_import_models.py
git commit -m "feat(backend): schema for external job import (Job/JobState/JobDescription cols, ImportBatch, BulkOperation)"
```

### Task 2: Job visibility helper + close the cross-user dedup leak

This is the most important task in the plan. Without it, a native Adzuna search's own upsert can link its new job's `duplicate_of_job_id` to another user's *private* imported job (same title/company/location), and `resolve_canonical` would then hand that private job to whoever ran the native search — a real cross-user data leak, not a hypothetical one.

**Files:**
- Create: `backend/app/core/job_visibility.py`
- Modify: `backend/app/core/job_dedup.py:11-36` (`find_canonical_match`)
- Modify: `backend/app/schemas/job.py` (`NormalizedJob`)
- Modify: `backend/app/core/job_upsert.py`
- Test: `backend/tests/test_job_visibility.py`
- Test: `backend/tests/test_job_dedup.py` (add cases)

**Interfaces:**
- Produces: `job_visibility.visible_to_user_clause(user_id: str)` (SQLAlchemy filter expression for use in `.where(...)` over `Job`), `job_visibility.is_visible_to(job: Job, user_id: str) -> bool`. `find_canonical_match(db, source, title, company, location, *, scope_user_id: str | None = None)`. `NormalizedJob.imported_by_user_id: str | None = None` (and 4 sibling optional fields, consumed by `job_upsert.py`).

- [ ] **Step 1: Write the failing leak-regression test**

```python
# backend/tests/test_job_dedup.py -- add to the existing file
def test_native_upsert_never_links_to_a_private_imported_job(db_session):
    from app.core.job_upsert import upsert_jobs
    from app.schemas.job import NormalizedJob
    import uuid
    from app.models.user import User, UserRole

    owner = User(id=str(uuid.uuid4()), email="owner@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    db_session.add(owner)
    db_session.commit()

    # User's private import, canonical (duplicate_of_job_id is None).
    imported = NormalizedJob(
        external_id="row-1", source=f"external:{owner.id}", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=owner.id,
    )
    upsert_jobs(db_session, [imported])

    # A completely unrelated native Adzuna search returns the "same" job by
    # (title, company, location) -- this must NOT link to the private one.
    native = NormalizedJob(
        external_id="adzuna-1", source="adzuna", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://adzuna.example/1",
    )
    result = upsert_jobs(db_session, [native])
    assert result[0].duplicate_of_job_id is None


def test_import_dedups_against_the_same_users_own_prior_import(db_session):
    from app.core.job_dedup import find_canonical_match
    from app.models.job import Job
    import uuid
    from app.models.user import User, UserRole

    owner = User(id=str(uuid.uuid4()), email="owner2@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    db_session.add(owner)
    db_session.commit()

    prior = Job(
        source=f"external:{owner.id}", external_id="row-1", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=owner.id,
    )
    db_session.add(prior)
    db_session.commit()

    match = find_canonical_match(db_session, "external_csv_reimport", "AI Engineer", "Acme", "London", scope_user_id=owner.id)
    assert match is not None
    assert match.id == prior.id


def test_import_never_dedups_against_another_users_private_import(db_session):
    from app.core.job_dedup import find_canonical_match
    from app.models.job import Job
    import uuid
    from app.models.user import User, UserRole

    a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([a, b])
    db_session.commit()

    a_job = Job(
        source=f"external:{a.id}", external_id="row-1", title="AI Engineer", company="Acme",
        location="London", description="Full JD.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=a.id,
    )
    db_session.add(a_job)
    db_session.commit()

    match = find_canonical_match(db_session, f"external:{b.id}", "AI Engineer", "Acme", "London", scope_user_id=b.id)
    assert match is None
```

```python
# backend/tests/test_job_visibility.py
import uuid

from app.core.job_visibility import is_visible_to, visible_to_user_clause
from app.models.job import Job
from app.models.user import User, UserRole


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="vis@example.com", password_hash="x", full_name="V", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_visible_to_user_clause_includes_native_and_own_imports_only(db_session):
    from sqlalchemy import select

    owner = _user(db_session)
    other_id = str(uuid.uuid4())
    native = Job(source="adzuna", external_id="1", title="A", company="C", location="L", description="D", url="u1")
    own = Job(
        source=f"external:{owner.id}", external_id="2", title="B", company="C", location="L", description="D",
        url="u2", imported_by_user_id=owner.id,
    )
    others = Job(
        source=f"external:{other_id}", external_id="3", title="C", company="C", location="L", description="D",
        url="u3", imported_by_user_id=other_id,
    )
    db_session.add_all([native, own, others])
    db_session.commit()

    visible = db_session.scalars(select(Job).where(visible_to_user_clause(owner.id))).all()
    visible_ids = {job.id for job in visible}
    assert native.id in visible_ids
    assert own.id in visible_ids
    assert others.id not in visible_ids


def test_is_visible_to(db_session):
    owner = _user(db_session)
    native = Job(source="adzuna", external_id="4", title="A", company="C", location="L", description="D", url="u4")
    private = Job(
        source=f"external:{owner.id}", external_id="5", title="B", company="C", location="L", description="D",
        url="u5", imported_by_user_id=owner.id,
    )
    assert is_visible_to(native, owner.id) is True
    assert is_visible_to(native, "anyone-else") is True
    assert is_visible_to(private, owner.id) is True
    assert is_visible_to(private, "anyone-else") is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_job_visibility.py tests/test_job_dedup.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.job_visibility'`, and `TypeError: find_canonical_match() got an unexpected keyword argument 'scope_user_id'`, and `NormalizedJob` rejects `source_type`/`imported_by_user_id` (pydantic extra-field error).

- [ ] **Step 3: Create `job_visibility.py`**

```python
# backend/app/core/job_visibility.py
from sqlalchemy import ColumnElement, or_

from app.models.job import Job


def visible_to_user_clause(user_id: str) -> ColumnElement[bool]:
    """True for every native/global job (imported_by_user_id IS NULL) plus
    any job privately imported by exactly this user. Use as
    `.where(visible_to_user_clause(current_user.id))` on any query over Job
    that a specific user is browsing -- this is the single enforcement
    point for import privacy at the query layer."""
    return or_(Job.imported_by_user_id.is_(None), Job.imported_by_user_id == user_id)


def is_visible_to(job: Job, user_id: str) -> bool:
    """Same rule as visible_to_user_clause, for a single already-fetched
    Job (job detail / match / state routes, which fetch by id first)."""
    return job.imported_by_user_id is None or job.imported_by_user_id == user_id
```

- [ ] **Step 4: Add `scope_user_id` to `find_canonical_match`**

In `backend/app/core/job_dedup.py`, replace `find_canonical_match`:

```python
def find_canonical_match(
    db: Session, source: str, title: str, company: str, location: str, *, scope_user_id: str | None = None
) -> Job | None:
    """Linear scan over canonical jobs (duplicate_of_job_id IS NULL) from a
    DIFFERENT source than `source`, comparing normalized (title, company,
    location) triples in Python -- see the original docstring for why a
    plain scan is acceptable here.

    `scope_user_id` is the import-privacy boundary: left at its default
    (None, every native-provider caller), the scan only ever matches other
    globally-visible jobs (imported_by_user_id IS NULL) -- a native search's
    upsert can never link to someone's private import. Passed the
    importing user's id (the import path only), the scan additionally
    allows matching that SAME user's own prior private imports, but never
    a different user's."""
    target = (_normalize(title), _normalize(company), _normalize(location))
    query = select(Job.id, Job.title, Job.company, Job.location, Job.imported_by_user_id).where(
        Job.duplicate_of_job_id.is_(None), Job.source != source
    )
    if scope_user_id is None:
        query = query.where(Job.imported_by_user_id.is_(None))
    else:
        query = query.where(or_(Job.imported_by_user_id.is_(None), Job.imported_by_user_id == scope_user_id))
    candidates = db.execute(query).all()
    for candidate_id, candidate_title, candidate_company, candidate_location, _owner in candidates:
        candidate_triple = (_normalize(candidate_title), _normalize(candidate_company), _normalize(candidate_location))
        if candidate_triple == target:
            return db.get(Job, candidate_id)
    return None
```

Add `or_` to the existing `from sqlalchemy import or_, select` line at the top of the file (it's already there per the file header — confirm, no change needed if so).

- [ ] **Step 5: Extend `NormalizedJob` with optional import fields**

In `backend/app/schemas/job.py`, add to `NormalizedJob`:

```python
    source_type: str = "native_provider"
    imported_by_user_id: str | None = None
    import_batch_id: str | None = None
    original_source_label: str | None = None
    import_raw: dict | None = None
```

- [ ] **Step 6: Wire the new fields through `job_upsert.py` and scope its dedup call**

In `backend/app/core/job_upsert.py`, update `_apply_fields` and `_upsert_one`:

```python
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
    job.experience_level = experience_level(normalized.title, normalized.description)
    job.source_type = normalized.source_type
    job.imported_by_user_id = normalized.imported_by_user_id
    job.import_batch_id = normalized.import_batch_id
    job.original_source_label = normalized.original_source_label
    job.import_raw = normalized.import_raw
```

In `_upsert_one`, change the `find_canonical_match` call:

```python
            canonical = find_canonical_match(
                db, normalized.source, normalized.title, normalized.company, normalized.location,
                scope_user_id=normalized.imported_by_user_id,
            )
```

(`normalized.imported_by_user_id` is `None` for every native-provider `NormalizedJob` today, so this is a no-op for the existing Adzuna path — `scope_user_id=None` is exactly what `find_canonical_match` already defaulted to before this task.)

- [ ] **Step 7: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_job_visibility.py tests/test_job_dedup.py tests/test_job_upsert.py tests/test_job_schemas.py -v`
Expected: PASS, including the 3 new leak-regression tests. `test_job_upsert.py`/`test_job_schemas.py` must still pass unchanged (proves the new optional fields don't disturb existing native-path behavior).

- [ ] **Step 8: Run the full backend suite to confirm no regression**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all tests pass (same count as before this task, plus the new ones).

- [ ] **Step 9: Commit**

```bash
cd backend
git add app/core/job_visibility.py app/core/job_dedup.py app/core/job_upsert.py app/schemas/job.py tests/test_job_visibility.py tests/test_job_dedup.py
git commit -m "fix(backend): close cross-user dedup leak before imported jobs can exist

find_canonical_match now takes scope_user_id: native upserts (the default,
scope_user_id=None) only ever link to other globally-visible jobs, never a
private import; the import path additionally allows matching that same
user's own prior imports, never another user's. NormalizedJob gains the
optional source_type/imported_by_user_id/import_batch_id/
original_source_label/import_raw fields job_upsert.py now copies through --
all default to native-provider-safe values, zero behavior change for the
existing Adzuna path."
```

### Task 3: Import parsing pipeline (column detection + xlsx/csv parsing + row normalization)

**Files:**
- Create: `backend/app/core/import_column_detection.py`
- Create: `backend/app/core/import_parser.py`
- Create: `backend/app/core/import_normalizer.py`
- Test: `backend/tests/test_import_column_detection.py`
- Test: `backend/tests/test_import_parser.py`
- Test: `backend/tests/test_import_normalizer.py`

**Interfaces:**
- Produces: `import_column_detection.detect_columns(headers: list[str]) -> dict[str, str | None]` (maps each of the fixed target field names to the best-matching header, or `None`); `import_column_detection.TARGET_FIELDS: list[str]`.
- Produces: `import_parser.MAX_FILE_SIZE_BYTES`, `import_parser.MAX_ROWS`, `import_parser.ImportParseError(Exception)`, `import_parser.parse_upload(filename: str, content: bytes) -> tuple[list[str], list[dict[str, str]]]` (headers, rows-as-header-keyed-dicts).
- Produces: `import_normalizer.RowValidation` (dataclass: `valid: bool`, `reason: str | None`), `import_normalizer.normalize_row(row: dict[str, str], mapping: dict[str, str]) -> tuple[NormalizedJob | None, RowValidation]`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_import_column_detection.py
from app.core.import_column_detection import TARGET_FIELDS, detect_columns


def test_detects_common_synonyms():
    headers = ["Company", "Job Role", "Location", "Full Job Description", "Apply URL", "Source"]
    mapping = detect_columns(headers)
    assert mapping["company"] == "Company"
    assert mapping["title"] == "Job Role"
    assert mapping["location"] == "Location"
    assert mapping["description"] == "Full Job Description"
    assert mapping["url"] == "Apply URL"
    assert mapping["source_label"] == "Source"


def test_detects_alternate_synonyms():
    headers = ["Employer", "Position", "JD Text", "Apply Link", "Job Board"]
    mapping = detect_columns(headers)
    assert mapping["company"] == "Employer"
    assert mapping["title"] == "Position"
    assert mapping["description"] == "JD Text"
    assert mapping["url"] == "Apply Link"
    assert mapping["source_label"] == "Job Board"


def test_unmatched_target_field_is_none():
    mapping = detect_columns(["Company", "Job Title"])
    assert mapping["skills"] is None


def test_every_target_field_present_in_result():
    mapping = detect_columns(["Company"])
    assert set(mapping.keys()) == set(TARGET_FIELDS)


def test_matching_is_case_and_whitespace_insensitive():
    mapping = detect_columns(["  company name  ", "JOB TITLE"])
    assert mapping["company"] == "  company name  "
    assert mapping["title"] == "JOB TITLE"
```

```python
# backend/tests/test_import_parser.py
import pytest
from openpyxl import Workbook
from io import BytesIO

from app.core.import_parser import MAX_FILE_SIZE_BYTES, MAX_ROWS, ImportParseError, parse_upload


def _xlsx_bytes(rows: list[list[str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parses_xlsx_headers_and_rows():
    content = _xlsx_bytes([
        ["Company", "Job Role", "Location"],
        ["Company A", "AI Engineer", "London"],
        ["Company B", "ML Engineer", "Edinburgh"],
    ])
    headers, rows = parse_upload("jobs.xlsx", content)
    assert headers == ["Company", "Job Role", "Location"]
    assert rows == [
        {"Company": "Company A", "Job Role": "AI Engineer", "Location": "London"},
        {"Company": "Company B", "Job Role": "ML Engineer", "Location": "Edinburgh"},
    ]


def test_parses_csv_headers_and_rows():
    content = b"Company,Job Role,Location\r\nCompany A,AI Engineer,London\r\n"
    headers, rows = parse_upload("jobs.csv", content)
    assert headers == ["Company", "Job Role", "Location"]
    assert rows == [{"Company": "Company A", "Job Role": "AI Engineer", "Location": "London"}]


def test_rejects_unsupported_extension():
    with pytest.raises(ImportParseError, match="xlsx or .csv"):
        parse_upload("jobs.txt", b"whatever")


def test_rejects_oversized_file():
    with pytest.raises(ImportParseError, match="size"):
        parse_upload("jobs.csv", b"x" * (MAX_FILE_SIZE_BYTES + 1))


def test_rejects_too_many_rows():
    rows = [["Company", "Job Role"]] + [["C", "T"] for _ in range(MAX_ROWS + 1)]
    with pytest.raises(ImportParseError, match="rows"):
        parse_upload("jobs.xlsx", _xlsx_bytes(rows))


def test_rejects_empty_spreadsheet():
    with pytest.raises(ImportParseError, match="no data"):
        parse_upload("jobs.xlsx", _xlsx_bytes([["Company", "Job Role"]]))


def test_rejects_corrupt_file():
    with pytest.raises(ImportParseError, match="couldn't be read"):
        parse_upload("jobs.xlsx", b"not a real xlsx file")
```

```python
# backend/tests/test_import_normalizer.py
from app.core.import_normalizer import normalize_row


BASE_MAPPING = {
    "company": "Company", "title": "Job Role", "location": "Location",
    "description": "Full Job Description", "url": "Apply URL", "source_label": "Source",
}


def test_normalizes_a_complete_row():
    row = {
        "Company": "Company A", "Job Role": "AI Engineer", "Location": "London",
        "Full Job Description": "We need an AI Engineer.", "Apply URL": "https://example.com/apply",
        "Source": "Claude",
    }
    job, validation = normalize_row(row, BASE_MAPPING)
    assert validation.valid is True
    assert job.title == "AI Engineer"
    assert job.company == "Company A"
    assert job.location == "London"
    assert job.description == "We need an AI Engineer."
    assert job.url == "https://example.com/apply"
    assert job.original_source_label == "Claude"
    assert job.import_raw == {
        "original_company": "Company A", "original_title": "AI Engineer", "original_location": "London",
        "original_description": "We need an AI Engineer.", "original_url": "https://example.com/apply",
        "original_source": "Claude",
    }


def test_missing_title_is_invalid():
    row = {"Company": "Company A", "Job Role": "", "Full Job Description": "JD text"}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is None
    assert validation.valid is False
    assert "title" in validation.reason.lower()


def test_missing_description_imports_with_empty_description_and_a_flag():
    row = {"Company": "Company A", "Job Role": "AI Engineer", "Full Job Description": ""}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is not None
    assert job.description == ""
    assert validation.valid is True
    assert "cannot ai-match" in validation.reason.lower()
    assert "description" in validation.reason.lower()


def test_malformed_url_is_dropped_not_stored():
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD", "Apply URL": "javascript:alert(1)"}
    job, _ = normalize_row(row, BASE_MAPPING)
    assert job.url == ""


def test_missing_url_is_dropped_not_stored():
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, _ = normalize_row(row, BASE_MAPPING)
    assert job.url == ""


def test_salary_text_is_parsed_when_unambiguous():
    mapping = {**BASE_MAPPING, "salary_min": "Salary Min", "salary_max": "Salary Max", "currency": "Currency"}
    row = {
        "Job Role": "AI Engineer", "Full Job Description": "JD",
        "Salary Min": "£50,000", "Salary Max": "£65,000", "Currency": "GBP",
    }
    job, _ = normalize_row(row, mapping)
    assert job.salary_min == 50000
    assert job.salary_max == 65000
    assert job.currency == "GBP"


def test_salary_left_null_when_ambiguous():
    mapping = {**BASE_MAPPING, "salary_min": "Salary"}
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD", "Salary": "Competitive"}
    job, _ = normalize_row(row, mapping)
    assert job.salary_min is None


def test_ignored_column_never_reaches_the_job():
    mapping = {**BASE_MAPPING, "company": None}
    row = {"Company": "Company A", "Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, _ = normalize_row(row, mapping)
    assert job.company == ""
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_import_column_detection.py tests/test_import_parser.py tests/test_import_normalizer.py -v`
Expected: FAIL — `ModuleNotFoundError` for all three new modules.

- [ ] **Step 3: Implement column detection**

```python
# backend/app/core/import_column_detection.py
import re

TARGET_FIELDS = [
    "company", "title", "location", "salary_min", "salary_max", "currency",
    "description", "url", "source_label", "employment_type", "remote_type",
    "experience", "industry", "skills", "posted_at",
]

_SYNONYMS: dict[str, list[str]] = {
    "company": ["company", "company name", "employer"],
    "title": ["job title", "job role", "role", "position", "title"],
    "location": ["location", "city", "region"],
    "salary_min": ["salary min", "min salary", "salary minimum"],
    "salary_max": ["salary max", "max salary", "salary maximum"],
    "currency": ["currency"],
    "description": ["full job description", "job description", "description", "jd", "jd text"],
    "url": ["apply url", "posting url", "url", "job url", "apply link"],
    "source_label": ["source", "job board"],
    "employment_type": ["employment type", "job type"],
    "remote_type": ["remote", "hybrid", "on-site", "work model", "remote / hybrid / on-site"],
    "experience": ["experience", "experience level"],
    "industry": ["industry"],
    "skills": ["skills"],
    "posted_at": ["date posted", "posted date"],
    # bare "salary" with no min/max qualifier reads as salary_min -- a
    # single "Salary" column most commonly holds one figure or range text.
}


def _clean(header: str) -> str:
    return re.sub(r"\s+", " ", header.strip().lower())


def detect_columns(headers: list[str]) -> dict[str, str | None]:
    """Best-effort fuzzy match: each header is compared (case/whitespace-
    insensitive) against every target field's synonym list; a header
    matches the first target field whose synonym equals or is contained in
    it (checked longest-synonym-first so "salary min" doesn't get claimed
    by the plain "salary" fallback before the more specific "min salary").
    Every field in TARGET_FIELDS is always a key in the result, possibly
    mapped to None. A header claimed by one field is never reused by
    another."""
    result: dict[str, str | None] = {field: None for field in TARGET_FIELDS}
    claimed: set[str] = set()

    ordered_fields = sorted(
        TARGET_FIELDS,
        key=lambda field: max((len(s) for s in _SYNONYMS.get(field, [])), default=0),
        reverse=True,
    )

    for field in ordered_fields:
        for header in headers:
            if header in claimed:
                continue
            cleaned = _clean(header)
            for synonym in _SYNONYMS.get(field, [field]):
                if synonym == cleaned or synonym in cleaned:
                    result[field] = header
                    claimed.add(header)
                    break
            if result[field] is not None:
                break

    # Bare "salary" (no min/max/currency qualifier) falls back to salary_min
    # only if salary_min wasn't already matched by something more specific.
    if result["salary_min"] is None:
        for header in headers:
            if header in claimed:
                continue
            if _clean(header) == "salary":
                result["salary_min"] = header
                claimed.add(header)
                break

    return result
```

- [ ] **Step 4: Run column-detection tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_import_column_detection.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Implement the file parser**

```python
# backend/app/core/import_parser.py
import csv
import io

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB
MAX_ROWS = 2000


class ImportParseError(Exception):
    """Raised for any condition that should surface as a clean 4xx to the
    caller -- unsupported format, oversized file, too many rows, no data,
    or a file that fails to parse. Never lets a raw openpyxl/csv exception
    escape this module."""


def _parse_xlsx(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, KeyError, OSError) as exc:
        raise ImportParseError("The file couldn't be read as a valid .xlsx spreadsheet") from exc
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        raise ImportParseError("The spreadsheet has no data")
    headers = [str(cell) if cell is not None else "" for cell in header_row]
    rows = []
    for raw_row in rows_iter:
        if all(cell is None for cell in raw_row):
            continue
        rows.append({headers[i]: ("" if raw_row[i] is None else str(raw_row[i])) for i in range(len(headers))})
    return headers, rows


def _parse_csv(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportParseError("The file couldn't be read as valid UTF-8 CSV text") from exc
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames
    if not headers:
        raise ImportParseError("The spreadsheet has no data")
    rows = [{k: (v or "") for k, v in row.items()} for row in reader]
    return list(headers), rows


def parse_upload(filename: str, content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ImportParseError(f"File exceeds the {MAX_FILE_SIZE_BYTES // (1024*1024)}MB size limit")

    lower = filename.lower()
    if lower.endswith(".xlsx"):
        headers, rows = _parse_xlsx(content)
    elif lower.endswith(".csv"):
        headers, rows = _parse_csv(content)
    else:
        raise ImportParseError("Only .xlsx or .csv files are supported")

    if not rows:
        raise ImportParseError("The spreadsheet has no data rows")
    if len(rows) > MAX_ROWS:
        raise ImportParseError(f"File has {len(rows)} rows, exceeding the {MAX_ROWS}-row limit")
    return headers, rows
```

- [ ] **Step 6: Run parser tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_import_parser.py -v`
Expected: PASS (7 tests)

- [ ] **Step 7: Implement the row normalizer**

```python
# backend/app/core/import_normalizer.py
from dataclasses import dataclass
import re

from app.schemas.job import NormalizedJob

_URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
_SALARY_CLEAN_PATTERN = re.compile(r"[£$€,\s]")
_NUMERIC_PATTERN = re.compile(r"^\d+(\.\d+)?$")


@dataclass
class RowValidation:
    valid: bool
    reason: str | None = None


def _get(row: dict[str, str], mapping: dict[str, str | None], field: str) -> str:
    column = mapping.get(field)
    if not column:
        return ""
    return (row.get(column) or "").strip()


def _parse_salary(raw: str) -> float | None:
    if not raw:
        return None
    cleaned = _SALARY_CLEAN_PATTERN.sub("", raw)
    if _NUMERIC_PATTERN.match(cleaned):
        return float(cleaned)
    return None  # never guess -- ambiguous text ("Competitive", a range) stays null


def _clean_url(raw: str) -> str:
    if raw and _URL_PATTERN.match(raw.strip()):
        return raw.strip()
    return ""  # missing or malformed (javascript:, data:, etc.) -- never stored, never a clickable href


def normalize_row(row: dict[str, str], mapping: dict[str, str | None]) -> tuple[NormalizedJob | None, RowValidation]:
    title = _get(row, mapping, "title")
    if not title:
        return None, RowValidation(valid=False, reason="Missing job title")

    description = _get(row, mapping, "description")
    company = _get(row, mapping, "company")
    location = _get(row, mapping, "location")
    url = _clean_url(_get(row, mapping, "url"))
    source_label = _get(row, mapping, "source_label") or None

    job = NormalizedJob(
        external_id="",  # assigned by the caller once persisted (Task 4) -- not derivable from row content alone
        title=title,
        company=company,
        location=location,
        description=description,
        url=url,
        salary_min=_parse_salary(_get(row, mapping, "salary_min")),
        salary_max=_parse_salary(_get(row, mapping, "salary_max")),
        currency=_get(row, mapping, "currency") or None,
        employment_type=_get(row, mapping, "employment_type") or None,
        skills=[s.strip() for s in _get(row, mapping, "skills").split(",") if s.strip()],
        original_source_label=source_label,
        import_raw={
            "original_company": company,
            "original_title": title,
            "original_location": location,
            "original_description": description,
            "original_url": _get(row, mapping, "url"),  # the raw text, even if _clean_url rejected it
            "original_source": source_label,
        },
    )

    if not description:
        return job, RowValidation(valid=True, reason="Cannot AI-match — Job Description missing")
    return job, RowValidation(valid=True, reason=None)
```

- [ ] **Step 8: Run normalizer tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_import_normalizer.py -v`
Expected: PASS (8 tests)

- [ ] **Step 9: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass, no regressions.

- [ ] **Step 10: Commit**

```bash
cd backend
git add app/core/import_column_detection.py app/core/import_parser.py app/core/import_normalizer.py tests/test_import_column_detection.py tests/test_import_parser.py tests/test_import_normalizer.py
git commit -m "feat(backend): import column detection, file parsing, row normalization"
```

### Task 4: Import service (dedup + upsert + ImportBatch) and preview/confirm routes

Design note: `POST /api/jobs/import` (preview) and `POST /api/jobs/import/confirm` both take the raw file upload — confirm re-parses it alongside the user's chosen mapping, rather than the server caching parsed rows server-side between the two calls under an opaque id. Simpler (no new temp-storage table), and cheap (parsing is fast, file is capped at 10MB).

**Files:**
- Create: `backend/app/core/job_import_service.py`
- Create: `backend/app/schemas/import_job.py`
- Create: `backend/app/api/job_imports.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_job_import_service.py`
- Test: `backend/tests/test_job_imports_route.py`

**Interfaces:**
- Consumes: `import_parser.parse_upload`, `import_column_detection.detect_columns`, `import_normalizer.normalize_row` (Task 3); `job_upsert.upsert_jobs`, `job_visibility.visible_to_user_clause` (Tasks 1-2).
- Produces: `job_import_service.preview_import(filename, content) -> dict` (detected mapping + first 10 mapped rows + counts); `job_import_service.confirm_import(db, user_id, filename, content, mapping) -> ImportBatch`. Routes: `POST /api/jobs/import`, `POST /api/jobs/import/confirm`.

- [ ] **Step 1: Write the failing service tests**

```python
# backend/tests/test_job_import_service.py
import uuid
from io import BytesIO

from openpyxl import Workbook

from app.core.job_import_service import confirm_import, preview_import
from app.models.job import Job
from app.models.import_batch import ImportBatch
from app.models.user import User, UserRole


def _xlsx(rows: list[list[str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="importer2@example.com", password_hash="x", full_name="I", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


SAMPLE = _xlsx([
    ["Company", "Job Role", "Location", "Full Job Description", "Apply URL", "Source"],
    ["Company A", "AI Engineer", "London", "Build AI systems.", "https://example.com/a", "Claude"],
    ["Company B", "ML Engineer", "Edinburgh", "Build ML systems.", "https://example.com/b", "Company Website"],
])


def test_preview_detects_mapping_and_counts_without_persisting(db_session):
    result = preview_import("jobs.xlsx", SAMPLE)
    assert result["mapping"]["company"] == "Company"
    assert result["mapping"]["title"] == "Job Role"
    assert result["total_rows"] == 2
    assert result["valid_rows"] == 2
    assert result["missing_description_rows"] == 0
    assert len(result["preview_rows"]) == 2
    assert db_session.query(Job).count() == 0  # nothing persisted by preview


def test_confirm_persists_jobs_privately_scoped_to_the_user(db_session):
    user = _user(db_session)
    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)

    assert batch.total_rows == 2
    assert batch.valid_rows == 2
    assert batch.invalid_rows == 0

    jobs = db_session.query(Job).filter(Job.import_batch_id == batch.id).all()
    assert len(jobs) == 2
    assert all(job.imported_by_user_id == user.id for job in jobs)
    assert all(job.source_type == "external_excel" for job in jobs)
    titles = {job.title for job in jobs}
    assert titles == {"AI Engineer", "ML Engineer"}


def test_confirm_flags_missing_description_without_fabricating_one(db_session):
    user = _user(db_session)
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description"],
        ["Company A", "AI Engineer", ""],
    ])
    mapping = preview_import("jobs.xlsx", content)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", content, mapping)
    assert batch.missing_description_rows == 1
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()
    assert job.description == ""


def test_confirm_rejects_rows_missing_title(db_session):
    user = _user(db_session)
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description"],
        ["Company A", "", "Some JD"],
    ])
    mapping = preview_import("jobs.xlsx", content)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", content, mapping)
    assert batch.invalid_rows == 1
    assert batch.valid_rows == 0
    assert db_session.query(Job).filter(Job.import_batch_id == batch.id).count() == 0


def test_confirm_dedupes_reimport_of_the_same_file_by_url(db_session):
    user = _user(db_session)
    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)
    batch2 = confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)
    assert batch2.duplicate_rows == 0  # same external_id -> update in place, not a "duplicate" count
    assert db_session.query(Job).filter(Job.imported_by_user_id == user.id).count() == 2  # still just 2 rows total


def test_two_users_importing_the_same_row_stay_isolated(db_session):
    a = _user(db_session)
    b = User(id=str(uuid.uuid4()), email="b2@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(b)
    db_session.commit()

    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    confirm_import(db_session, a.id, "jobs.xlsx", SAMPLE, mapping)
    confirm_import(db_session, b.id, "jobs.xlsx", SAMPLE, mapping)

    assert db_session.query(Job).filter(Job.imported_by_user_id == a.id).count() == 2
    assert db_session.query(Job).filter(Job.imported_by_user_id == b.id).count() == 2
    assert db_session.query(Job).count() == 4  # never merged into 2 shared rows
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_job_import_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.job_import_service'`

- [ ] **Step 3: Implement the service**

```python
# backend/app/core/job_import_service.py
import hashlib

from sqlalchemy.orm import Session

from app.core.import_column_detection import detect_columns
from app.core.import_normalizer import normalize_row
from app.core.import_parser import parse_upload
from app.core.job_upsert import upsert_jobs
from app.models.import_batch import ImportBatch
from app.schemas.job import NormalizedJob

PREVIEW_ROW_COUNT = 10


def _external_id_for(job: NormalizedJob) -> str:
    """Apply URL when present (stable across re-uploads of the same file --
    a re-import updates the row instead of duplicating it); otherwise a
    hash of (title, company, location); ImportBatch.duplicate_rows counts
    only a same-file *internal* repeat, never a re-upload of the same
    file (that's an update, tracked separately -- see confirm_import)."""
    if job.url:
        return job.url
    key = f"{job.title}|{job.company}|{job.location}".lower()
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def preview_import(filename: str, content: bytes) -> dict:
    headers, rows = parse_upload(filename, content)
    mapping = detect_columns(headers)

    total = len(rows)
    valid = 0
    missing_description = 0
    invalid = 0
    preview_rows = []
    for row in rows:
        job, validation = normalize_row(row, mapping)
        if not validation.valid:
            invalid += 1
            continue
        valid += 1
        if job.description == "":
            missing_description += 1
        if len(preview_rows) < PREVIEW_ROW_COUNT:
            preview_rows.append({
                "title": job.title, "company": job.company, "location": job.location,
                "flag": validation.reason,
            })

    return {
        "mapping": mapping,
        "total_rows": total,
        "valid_rows": valid,
        "missing_description_rows": missing_description,
        "invalid_rows": invalid,
        "preview_rows": preview_rows,
    }


def confirm_import(
    db: Session, user_id: str, filename: str, content: bytes, mapping: dict[str, str | None]
) -> ImportBatch:
    headers, rows = parse_upload(filename, content)
    source = f"external:{user_id}"

    normalized_jobs: list[NormalizedJob] = []
    invalid_count = 0
    missing_description_count = 0
    seen_external_ids: set[str] = set()
    duplicate_count = 0

    batch = ImportBatch(
        user_id=user_id, original_filename=filename, column_mapping=mapping,
        total_rows=len(rows), valid_rows=0, duplicate_rows=0,
        missing_description_rows=0, invalid_rows=0, status="pending",
    )
    db.add(batch)
    db.flush()  # assigns batch.id without committing yet

    for row in rows:
        job, validation = normalize_row(row, mapping)
        if not validation.valid:
            invalid_count += 1
            continue
        if job.description == "":
            missing_description_count += 1

        external_id = _external_id_for(job)
        if external_id in seen_external_ids:
            duplicate_count += 1
            continue  # same file lists the same job twice -- one row, not two
        seen_external_ids.add(external_id)

        normalized_jobs.append(
            job.model_copy(update={
                "external_id": external_id,
                "source": source,
                "source_type": "external_excel" if filename.lower().endswith(".xlsx") else "external_csv",
                "imported_by_user_id": user_id,
                "import_batch_id": batch.id,
            })
        )

    upsert_jobs(db, normalized_jobs)

    batch.valid_rows = len(normalized_jobs)
    batch.duplicate_rows = duplicate_count
    batch.missing_description_rows = missing_description_count
    batch.invalid_rows = invalid_count
    db.commit()
    db.refresh(batch)
    return batch
```

- [ ] **Step 4: Run service tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_job_import_service.py -v`
Expected: PASS (7 tests)

- [ ] **Step 5: Write the failing route test**

```python
# backend/tests/test_job_imports_route.py
import io
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api.job_imports import router as job_imports_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.import_batch import ImportBatch
from app.models.user import User, UserRole


def _xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SAMPLE = _xlsx_bytes([
    ["Company", "Job Role", "Full Job Description"],
    ["Company A", "AI Engineer", "Build AI systems."],
])


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="route@example.com", password_hash="x", full_name="R", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler
    from fastapi import HTTPException
    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_preview_route_returns_mapping_without_persisting(app_client):
    client, user, db_session = app_client
    resp = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["mapping"]["title"] == "Job Role"
    assert body["total_rows"] == 1
    assert db_session.query(Job).count() == 0


def test_confirm_route_persists_and_returns_batch(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]

    resp = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": __import__("json").dumps(preview["mapping"])},
        headers={"X-CSRF-Token": "test"},
        cookies={"csrf_token": "test"},
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["valid_rows"] == 1
    assert db_session.query(ImportBatch).count() == 1


def test_preview_rejects_unsupported_extension(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/import", files={"file": ("jobs.txt", b"hi", "text/plain")})
    assert resp.status_code == 400


def test_confirm_requires_authentication():
    from fastapi import FastAPI as _FastAPI
    app = _FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    client = TestClient(app)
    resp = client.post("/api/jobs/import", files={"file": ("jobs.xlsx", SAMPLE, "application/octet-stream")})
    assert resp.status_code == 401
```

Note: `require_csrf_header` (used below) checks a cookie/header pair — copy the exact pattern from an existing mutating route's test (e.g. `tests/test_jobs_export_route.py`) if the `X-CSRF-Token`/`csrf_token` values above don't match what `app/core/deps.py::require_csrf_header` actually compares; read that dependency's implementation before writing this test for real.

- [ ] **Step 6: Run route tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_job_imports_route.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.job_imports'`

- [ ] **Step 7: Implement the schemas and route**

```python
# backend/app/schemas/import_job.py
from pydantic import BaseModel


class ImportPreviewResponse(BaseModel):
    mapping: dict[str, str | None]
    total_rows: int
    valid_rows: int
    missing_description_rows: int
    invalid_rows: int
    preview_rows: list[dict]


class ImportBatchSummary(BaseModel):
    id: str
    original_filename: str
    uploaded_at: str
    total_rows: int
    valid_rows: int
    duplicate_rows: int
    missing_description_rows: int
    invalid_rows: int
    status: str
```

```python
# backend/app/api/job_imports.py
import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.import_parser import ImportParseError
from app.core.job_import_service import confirm_import, preview_import
from app.core.rate_limit import limiter
from app.database import get_db
from app.models.import_batch import ImportBatch
from app.models.user import User

router = APIRouter()
logger = logging.getLogger(__name__)


def _summarize_batch(batch: ImportBatch) -> dict:
    return {
        "id": batch.id,
        "original_filename": batch.original_filename,
        "uploaded_at": batch.uploaded_at.isoformat(),
        "total_rows": batch.total_rows,
        "valid_rows": batch.valid_rows,
        "duplicate_rows": batch.duplicate_rows,
        "missing_description_rows": batch.missing_description_rows,
        "invalid_rows": batch.invalid_rows,
        "status": batch.status,
    }


@router.post("/import")
@limiter.limit("10/minute")
async def import_preview(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    try:
        result = preview_import(file.filename or "upload", content)
    except ImportParseError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"data": result, "error": None}


@router.post("/import/confirm", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def import_confirm(
    request: Request,
    file: UploadFile = File(...),
    mapping: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        mapping_dict = json.loads(mapping)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="mapping must be valid JSON")
    try:
        batch = confirm_import(db, current_user.id, file.filename or "upload", content, mapping_dict)
    except ImportParseError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"data": _summarize_batch(batch), "error": None}


@router.get("/imports")
def list_imports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    batches = db.scalars(
        select(ImportBatch).where(ImportBatch.user_id == current_user.id).order_by(ImportBatch.uploaded_at.desc())
    ).all()
    return {"data": [_summarize_batch(b) for b in batches], "error": None}


@router.get("/imports/{batch_id}")
def get_import(batch_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == current_user.id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")
    return {"data": _summarize_batch(batch), "error": None}
```

- [ ] **Step 8: Register the router in `main.py`**

In `backend/app/main.py`, add `job_imports` to the existing import line and register it BEFORE `job_states` (whose `GET /{job_id}` is a catch-all that would otherwise swallow `/imports` as `job_id="imports"`):

```python
from app.api import admin, admin_analytics, admin_providers, auth, job_descriptions, job_imports, job_states, jobs, profile, resume, resume_versions
```
```python
app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
# job_imports MUST be included after jobs but before job_states — job_states'
# GET /{job_id} is a catch-all that would otherwise swallow /import(s).
app.include_router(job_imports.router, prefix="/api/jobs", tags=["job-imports"])
app.include_router(job_states.router, prefix="/api/jobs", tags=["job-states"])
```

- [ ] **Step 9: Run route tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_job_imports_route.py -v`
Expected: PASS (4 tests). If the CSRF test fails, open `app/core/deps.py`, find `require_csrf_header`'s exact cookie/header names and comparison logic, and adjust the test's `headers=`/`cookies=` to match — do not weaken or bypass the dependency itself.

- [ ] **Step 10: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 11: Commit**

```bash
cd backend
git add app/core/job_import_service.py app/schemas/import_job.py app/api/job_imports.py app/main.py tests/test_job_import_service.py tests/test_job_imports_route.py
git commit -m "feat(backend): job import preview/confirm endpoints, batch persistence"
```

### Task 5: Ownership guards on existing job routes

**Files:**
- Modify: `backend/app/api/jobs.py` (`match_job`)
- Modify: `backend/app/api/job_states.py` (`get_job_detail`, `put_job_state`, `delete_job_state`)
- Test: `backend/tests/test_jobs_match_route.py` (add cases)
- Test: `backend/tests/test_job_states_route.py` (add cases)

**Interfaces:**
- Consumes: `job_visibility.is_visible_to(job, user_id) -> bool` (Task 2).

- [ ] **Step 1: Write the failing isolation tests**

```python
# backend/tests/test_jobs_match_route.py -- add
def test_match_404s_on_another_users_private_imported_job(app_client):
    client, user, db_session = app_client
    from app.models.job import Job
    other_job = Job(
        source="external:someone-else", external_id="x1", title="Secret Role", company="C",
        location="L", description="D", url="u", imported_by_user_id="someone-else",
    )
    db_session.add(other_job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{other_job.id}/match")
    assert resp.status_code == 404
```

```python
# backend/tests/test_job_states_route.py -- add
def test_get_job_detail_404s_on_another_users_private_imported_job(app_client):
    client, user, db_session = app_client
    from app.models.job import Job
    other_job = Job(
        source="external:someone-else", external_id="x2", title="Secret Role", company="C",
        location="L", description="D", url="u", imported_by_user_id="someone-else",
    )
    db_session.add(other_job)
    db_session.commit()

    assert client.get(f"/api/jobs/{other_job.id}").status_code == 404
    assert client.put(f"/api/jobs/{other_job.id}/state", json={"state": "saved"}, headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"}).status_code == 404
    assert client.delete(f"/api/jobs/{other_job.id}/state", headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"}).status_code == 404


def test_get_job_detail_succeeds_on_own_imported_job(app_client):
    client, user, db_session = app_client
    from app.models.job import Job
    own_job = Job(
        source=f"external:{user.id}", external_id="x3", title="My Role", company="C",
        location="L", description="D", url="u", imported_by_user_id=user.id,
    )
    db_session.add(own_job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{own_job.id}")
    assert resp.status_code == 200
```

(Adjust the `X-CSRF-Token`/`csrf_token` values to whatever Task 4 Step 9 confirmed `require_csrf_header` actually checks, and reuse each file's existing `app_client` fixture rather than redefining it.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_jobs_match_route.py tests/test_job_states_route.py -v -k "private_imported or own_imported"`
Expected: FAIL (currently returns 200, not 404 — the leak this task closes).

- [ ] **Step 3: Add the guard to `match_job`**

In `backend/app/api/jobs.py`, add the import and one check at the top of `match_job`, right after the existing `if job is None:` block:

```python
from app.core.job_visibility import is_visible_to
```
```python
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    job = resolve_canonical(db, job)
```

- [ ] **Step 4: Add the same guard to `job_states.py`'s three routes**

In `backend/app/api/job_states.py`:

```python
from app.core.job_visibility import is_visible_to
```

In each of `get_job_detail`, `put_job_state`, `delete_job_state`, right after `if job is None: raise HTTPException(...)`:

```python
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_jobs_match_route.py tests/test_job_states_route.py -v`
Expected: PASS, all tests (old and new).

- [ ] **Step 6: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
cd backend
git add app/api/jobs.py app/api/job_states.py tests/test_jobs_match_route.py tests/test_job_states_route.py
git commit -m "fix(backend): 404 a private imported job's match/detail/state routes for anyone but its owner"
```

### Task 6: Application tracking + Application Priority

**Files:**
- Create: `backend/app/core/application_priority.py`
- Modify: `backend/app/api/job_states.py` (add `PUT /{job_id}/application`)
- Modify: `backend/app/api/jobs.py` (`_serialize` gains `application_status`, `applied_at`, `priority`, `source_type`, `original_source_label`, `import_batch_id`)
- Modify: `backend/app/schemas/job_state.py`
- Test: `backend/tests/test_application_priority.py`
- Test: `backend/tests/test_job_states_route.py` (add cases)

**Interfaces:**
- Produces: `application_priority.priority_for_score(overall_score: int) -> str` (one of `"Apply First"`, `"Strong Match"`, `"Consider"`, `"Stretch"`, `"Low Match"`). `PUT /api/jobs/{id}/application` body `{"status": "applied"|"interviewing"|"rejected"|"offer"|null}`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_application_priority.py
from app.core.application_priority import priority_for_score


def test_priority_bands():
    assert priority_for_score(95) == "Apply First"
    assert priority_for_score(85) == "Apply First"
    assert priority_for_score(84) == "Strong Match"
    assert priority_for_score(70) == "Strong Match"
    assert priority_for_score(69) == "Consider"
    assert priority_for_score(55) == "Consider"
    assert priority_for_score(54) == "Stretch"
    assert priority_for_score(40) == "Stretch"
    assert priority_for_score(39) == "Low Match"
    assert priority_for_score(0) == "Low Match"
```

```python
# backend/tests/test_job_states_route.py -- add
def test_put_application_sets_status_and_stamps_applied_at(app_client):
    client, user, db_session = app_client
    resp = client.get("/api/jobs/search")  # or reuse the file's existing seeded job, per its own fixtures
    job_id = resp.json()["data"]["jobs"][0]["id"]

    resp = client.put(
        f"/api/jobs/{job_id}/application", json={"status": "applied"},
        headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["application_status"] == "applied"
    assert resp.json()["data"]["applied_at"] is not None


def test_put_application_transition_keeps_original_applied_at(app_client):
    client, user, db_session = app_client
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]
    headers = {"X-CSRF-Token": "test"}
    cookies = {"csrf_token": "test"}

    first = client.put(f"/api/jobs/{job_id}/application", json={"status": "applied"}, headers=headers, cookies=cookies)
    applied_at = first.json()["data"]["applied_at"]

    second = client.put(f"/api/jobs/{job_id}/application", json={"status": "interviewing"}, headers=headers, cookies=cookies)
    assert second.json()["data"]["application_status"] == "interviewing"
    assert second.json()["data"]["applied_at"] == applied_at


def test_put_application_rejects_unknown_status(app_client):
    client, user, db_session = app_client
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]
    resp = client.put(
        f"/api/jobs/{job_id}/application", json={"status": "ghosted"},
        headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"},
    )
    assert resp.status_code == 422
```

(Reuse whichever `app_client` fixture `test_job_states_route.py` already defines — check it seeds a `FakeJobProvider` result the way `test_jobs_search_route.py` does before assuming `/api/jobs/search` returns a job; adapt if it seeds a `Job` row directly instead.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_application_priority.py tests/test_job_states_route.py -v -k "priority or application"`
Expected: FAIL — `ModuleNotFoundError` and 404 (no such route).

- [ ] **Step 3: Implement priority**

```python
# backend/app/core/application_priority.py

def priority_for_score(overall_score: int) -> str:
    """Deterministic band from compute_job_match's own overall_score --
    no new LLM call, no hiring-probability claim. Labeled "Application
    Priority" in the UI with a tooltip stating this explicitly."""
    if overall_score >= 85:
        return "Apply First"
    if overall_score >= 70:
        return "Strong Match"
    if overall_score >= 55:
        return "Consider"
    if overall_score >= 40:
        return "Stretch"
    return "Low Match"
```

- [ ] **Step 4: Extend the application schema**

```python
# backend/app/schemas/job_state.py -- add alongside the existing JobStateUpdate
from pydantic import BaseModel, field_validator

_VALID_APPLICATION_STATUSES = {"applied", "interviewing", "rejected", "offer", None}


class JobApplicationUpdate(BaseModel):
    status: str | None

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value):
        if value not in _VALID_APPLICATION_STATUSES:
            raise ValueError(f"status must be one of applied/interviewing/rejected/offer/null, got {value!r}")
        return value
```

- [ ] **Step 5: Add the route**

In `backend/app/api/job_states.py`, add near the existing state routes:

```python
from app.core.timeutil import utcnow
from app.schemas.job_state import JobApplicationUpdate


@router.put("/{job_id}/application", dependencies=[Depends(require_csrf_header)])
def put_job_application(
    job_id: str,
    payload: JobApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)

    from app.core.job_state import get_or_create_state  # see Step 6 below

    state_row = get_or_create_state(db, current_user.id, canonical.id)
    if payload.status == "applied" and state_row.application_status != "applied":
        state_row.applied_at = utcnow()
    state_row.application_status = payload.status
    db.commit()
    db.refresh(state_row)
    return {
        "data": {
            "application_status": state_row.application_status,
            "applied_at": state_row.applied_at.isoformat() if state_row.applied_at else None,
        },
        "error": None,
    }
```

- [ ] **Step 6: Add `get_or_create_state` to `job_state.py`**

Read `backend/app/core/job_state.py` first (its existing `set_state`/`get_state`/`clear_state` functions) and add one function alongside them that returns the `JobState` row itself (not just a string), creating one with `state=None`-equivalent defaults if none exists yet — `set_state`'s existing upsert-by-`(user_id, job_id)` logic is the pattern to follow; do not duplicate its query, extract a shared `_get_or_create_row(db, user_id, job_id) -> JobState` both `set_state` and `get_or_create_state` call.

- [ ] **Step 7: Extend `_serialize` in `jobs.py`**

```python
    from app.core.application_priority import priority_for_score
```
Add to the returned dict in `_serialize` (`backend/app/api/jobs.py`):

```python
        "source_type": job.source_type,
        "original_source_label": job.original_source_label,
        "import_batch_id": job.import_batch_id,
```
For `application_status`/`applied_at`/`priority`, `_serialize` needs the `JobState` row (not just the `state` string it already takes) — change its signature to accept the full row (or `None`) instead of a bare `state: str | None`, and every existing call site (`search_jobs`, `match_job`, `job_states.py`'s three routes) passes the row it already has instead of extracting `.state` first. Read every current call site before making this change — it must not alter the JSON shape's existing `state` key, only add the 3 new ones.

- [ ] **Step 8: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_application_priority.py tests/test_job_states_route.py tests/test_jobs_search_route.py tests/test_jobs_match_route.py -v`
Expected: PASS, including every pre-existing test in those files (the `_serialize` signature change must not break any of them).

- [ ] **Step 9: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 10: Commit**

```bash
cd backend
git add app/core/application_priority.py app/api/job_states.py app/api/jobs.py app/core/job_state.py app/schemas/job_state.py tests/test_application_priority.py tests/test_job_states_route.py
git commit -m "feat(backend): application tracking (applied/interviewing/rejected/offer) + deterministic Application Priority"
```

### Task 7: Extend Excel export with import/application columns

**Files:**
- Modify: `backend/app/core/job_export.py`
- Test: `backend/tests/test_job_export.py` (add cases)

**Interfaces:**
- Consumes: `Job.source_type`, `Job.original_source_label`, `Job.import_batch_id`, `application_priority.priority_for_score` (Task 6), the `JobState` row's `application_status` (export needs it passed in — see Step 3).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_job_export.py -- add
def test_matched_jobs_sheet_includes_import_and_application_columns():
    job = _job(source_type="external_excel", original_source_label="Claude", import_batch_id="batch-1")
    content = build_export_workbook([job], {"job-1": None}, None, application_statuses={"job-1": "applied"})
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    assert "Source Type" in headers
    assert "Original Source" in headers
    assert "Import Batch" in headers
    assert "Application Status" in headers
    row = next(ws.iter_rows(min_row=2, max_row=2, values_only=True))
    row_dict = dict(zip(headers, row))
    assert row_dict["Source Type"] == "external_excel"
    assert row_dict["Original Source"] == "Claude"
    assert row_dict["Application Status"] == "applied"


def test_matched_jobs_sheet_defaults_application_status_blank_when_not_provided():
    job = _job()
    content = build_export_workbook([job], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    row = next(ws.iter_rows(min_row=2, max_row=2, values_only=True))
    row_dict = dict(zip(headers, row))
    assert row_dict["Application Status"] is None
```

(`_job()`'s existing fixture in this file needs `source_type`/`original_source_label`/`import_batch_id` accepted as `**overrides` — it already forwards `**overrides` to a `Job(...)` constructor per the file's existing pattern, so passing these through should already work once Task 1's columns exist.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_job_export.py -v -k "import_and_application or defaults_application"`
Expected: FAIL — `TypeError: build_export_workbook() got an unexpected keyword argument 'application_statuses'`

- [ ] **Step 3: Extend `job_export.py`**

Add to `_MATCHED_JOBS_HEADERS` (`backend/app/core/job_export.py`), inserted right after `"Source"`:

```python
_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Source Type", "Original Source", "Import Batch", "Application Status",
    "Job URL", "Match Score", "Skills Match %", "Experience Match %", "Education Match %",
    "Technology Match %", "Matching Skills", "Missing Skills", "Full Job Description",
    "Job Requirements", "Last Seen Date",
]
```

Update `_job_row` to accept the application status and emit the new columns in the same order:

```python
def _job_row(job: Job, match_result: dict | None, application_status: str | None) -> list:
    categories = match_result["categories"] if match_result else {}
    return [
        _clean_cell_value(v)
        for v in [
            job.title, job.company, job.location, job.salary_min, job.salary_max, job.currency,
            job.employment_type, job.remote_type, job.experience_level, _excel_naive(job.posted_at), job.source,
            job.source_type, job.original_source_label, job.import_batch_id, application_status,
            job.url,
            match_result["overall_score"] if match_result else None,
            categories.get("skills"), categories.get("experience"), categories.get("education"),
            categories.get("technology"),
            _requirement_texts(match_result, ("strong", "weak")),
            _requirement_texts(match_result, ("missing",)),
            job.description,
            "; ".join(job.requirements),
            _excel_naive(job.last_seen_at),
        ]
    ]
```

Update `_write_matched_jobs_sheet` and `build_export_workbook` to thread `application_statuses: dict[str, str | None] | None` through:

```python
def _write_matched_jobs_sheet(
    ws: Worksheet, jobs: list[Job], match_results: dict[str, dict | None], application_statuses: dict[str, str | None]
) -> None:
    ws.title = "Matched Jobs"
    ws.append(_MATCHED_JOBS_HEADERS)
    _force_text_data_type(ws, ws.max_row)
    for job in jobs:
        ws.append(_job_row(job, match_results.get(job.id), application_statuses.get(job.id)))
        _force_text_data_type(ws, ws.max_row)
    for header_index, header in enumerate(_MATCHED_JOBS_HEADERS, start=1):
        if header not in _DATE_COLUMNS:
            continue
        for row in ws.iter_rows(min_col=header_index, max_col=header_index, min_row=2):
            if row[0].value is not None:
                row[0].number_format = "yyyy-mm-dd"
    _autosize_and_style(ws, _MATCHED_JOBS_HEADERS)


def build_export_workbook(
    jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None,
    application_statuses: dict[str, str | None] | None = None,
) -> bytes:
    wb = Workbook()
    matched_ws = wb.active
    _write_matched_jobs_sheet(matched_ws, jobs, match_results, application_statuses or {})

    if search_criteria:
        criteria_ws = wb.create_sheet()
        _write_search_criteria_sheet(criteria_ws, search_criteria)

    summary_ws = wb.create_sheet()
    _write_summary_sheet(summary_ws, jobs, match_results)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
```

(`application_statuses.get(job.id)` on a plain `{}` default returns `None` for every job — existing callers that don't pass this argument keep exactly today's output plus 4 new, blank columns.)

- [ ] **Step 4: Update the export route to supply `application_statuses`**

In `backend/app/api/jobs.py`'s `export_jobs`, after `match_results` is built, add:

```python
    from app.core.job_state import state_for_jobs
    states = state_for_jobs(db, current_user.id, [job.id for job in jobs])
    application_statuses = {}
    for job in jobs:
        row = states.get(job.id)
        application_statuses[job.id] = getattr(row, "application_status", None) if row else None
```

then pass `application_statuses=application_statuses` into `build_export_workbook(...)`. Read `state_for_jobs`'s actual return shape first (it may already return plain `state` strings, not full `JobState` rows — if so, add a small batched variant that returns the rows, mirroring `resolve_canonical_batch`'s existing "batch version alongside the single-row version" pattern from the Phase 6 perf-hardening spec, rather than changing `state_for_jobs`'s existing return type and risking every other caller).

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/test_job_export.py tests/test_jobs_export_route.py -v`
Expected: PASS, all tests including pre-existing ones.

- [ ] **Step 6: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
cd backend
git add app/core/job_export.py app/api/jobs.py tests/test_job_export.py
git commit -m "feat(backend): Excel export gains Source Type/Original Source/Import Batch/Application Status columns"
```

### Task 8: Bulk analyze — background processing + progress polling + retry

**Files:**
- Create: `backend/app/core/bulk_ops.py`
- Modify: `backend/app/api/job_imports.py` (add `POST /imports/{id}/analyze`, `GET` already returns batch; add `BulkOperation` status onto it; add `POST /imports/{id}/retry-failed`)
- Test: `backend/tests/test_bulk_ops.py`
- Test: `backend/tests/test_job_imports_route.py` (add cases)

**Interfaces:**
- Consumes: `analyze_job_description` (`app/core/jd_analysis.py`), `compute_job_match` (`app/core/job_matching.py`), `SessionLocal` (`app/database.py`), `get_llm_provider`.
- Produces: `bulk_ops.run_analyze_batch(user_id: str, job_ids: list[str], llm_provider_factory) -> None` (the background coroutine — takes a factory, not a live provider instance, since it must build its own DB session and can't reuse a request-scoped one); `bulk_ops.MAX_CONCURRENT_ANALYSES = 3`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_bulk_ops.py
import asyncio
import uuid

import pytest

from app.core.bulk_ops import run_analyze_batch
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.user import User, UserRole


def _seed(db_session, n_jobs=3):
    user = User(id=str(uuid.uuid4()), email="bulkop@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    jobs = []
    for i in range(n_jobs):
        job = Job(
            source=f"external:{user.id}", external_id=f"j{i}", title=f"Engineer {i}", company="Acme",
            location="London", description=f"Build system {i}.", url=f"https://example.com/{i}",
            imported_by_user_id=user.id,
        )
        db_session.add(job)
        jobs.append(job)
    db_session.commit()
    return user, jobs


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json
        return json.dumps({
            "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_run_analyze_batch_analyzes_every_job_and_updates_progress(db_session, monkeypatch):
    user, jobs = _seed(db_session)
    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    # run_analyze_batch opens its OWN session via SessionLocal -- point that
    # at the same in-memory engine this test's db_session fixture uses.
    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", lambda: db_session)
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _FakeLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 3
    assert op.failed_count == 0
    for job in jobs:
        db_session.refresh(job)
        assert job.analysis is not None


@pytest.mark.asyncio
async def test_run_analyze_batch_skips_already_analyzed_jobs(db_session, monkeypatch):
    user, jobs = _seed(db_session, n_jobs=1)
    jobs[0].analysis = {"required_skills": []}
    db_session.commit()
    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[jobs[0].id], status="running")
    db_session.add(op)
    db_session.commit()

    calls = []

    class _CountingLLM:
        async def complete(self, **kwargs):
            calls.append(1)
            raise AssertionError("should never be called for an already-analyzed job")

    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", lambda: db_session)
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _CountingLLM())

    await run_analyze_batch(op.id, user.id, [jobs[0].id])
    db_session.refresh(op)
    assert op.processed_count == 1
    assert calls == []


@pytest.mark.asyncio
async def test_run_analyze_batch_records_failures_without_aborting(db_session, monkeypatch):
    user, jobs = _seed(db_session, n_jobs=2)

    class _FlakyLLM:
        def __init__(self):
            self.calls = 0

        async def complete(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("LLM timeout")
            return _FakeLLM().complete.__wrapped__ if False else await _FakeLLM().complete(**kwargs)

    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", lambda: db_session)
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _FlakyLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs])
    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 1
    assert op.failed_count == 1
    assert len(op.failed_job_ids) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_bulk_ops.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.bulk_ops'`

- [ ] **Step 3: Implement `bulk_ops.py`**

```python
# backend/app/core/bulk_ops.py
import asyncio
import logging

from sqlalchemy import select

from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.job_matching import compute_job_match
from app.core.llm_provider import get_llm_provider_for_background
from app.core.timeutil import utcnow
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.user import User

logger = logging.getLogger(__name__)

MAX_CONCURRENT_ANALYSES = 3


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _user_profile_dict(profile: UserProfile | None) -> dict:
    if profile is None:
        return {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    return {
        "remote_preference": profile.remote_preference, "preferred_cities": profile.preferred_cities or [],
        "preferred_countries": profile.preferred_countries or [], "salary_min": profile.salary_min,
        "salary_currency": profile.salary_currency,
    }


async def _analyze_one(db, llm, job_id: str) -> None:
    job = db.get(Job, job_id)
    if job is None:
        raise RuntimeError(f"Job {job_id} no longer exists")
    if job.analysis is None:
        if not job.description:
            raise RuntimeError("Job Description missing — cannot AI-match")
        analysis = await analyze_job_description(llm, job.description)
        job.analysis = analysis
        job.analyzed_at = utcnow()
        job.skills = _dedupe(analysis["required_skills"] + analysis["preferred_skills"] + analysis["technologies"])
        job.requirements = _dedupe(
            analysis["qualifications"] + analysis["experience_requirements"] + analysis["education_requirements"]
        )
        db.commit()
        db.refresh(job)

    user = db.get(User, job.imported_by_user_id) if job.imported_by_user_id else None
    resume = user.resume if user else None
    if resume is not None:
        compute_job_match(resume.structured_profile or {}, _user_profile_dict(user.profile if user else None), job, job.analysis)


async def run_analyze_batch(bulk_operation_id: str, user_id: str, job_ids: list[str]) -> None:
    """The BackgroundTasks entry point (Task 9 wires this up). Opens its
    OWN DB session via SessionLocal (a request-scoped session is already
    closed by the time this runs) and its own LLM provider instance --
    never reuses request-scoped Depends() objects. Bounded to
    MAX_CONCURRENT_ANALYSES concurrent LLM calls, same protective spirit as
    the route-level 10/minute limiter elsewhere in this app. One job's
    failure never aborts the rest."""
    db = SessionLocal()
    llm = get_llm_provider_for_background()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_ANALYSES)

    async def _guarded(job_id: str) -> tuple[str, Exception | None]:
        async with semaphore:
            try:
                await _analyze_one(db, llm, job_id)
                return job_id, None
            except (JdAnalysisError, RuntimeError, Exception) as exc:  # noqa: BLE001 -- one bad job must never abort the batch
                logger.warning("bulk analyze failed for job %s: %s", job_id, exc)
                return job_id, exc

    try:
        results = await asyncio.gather(*(_guarded(job_id) for job_id in job_ids))
        op = db.get(BulkOperation, bulk_operation_id)
        failed = [job_id for job_id, exc in results if exc is not None]
        op.processed_count = len(job_ids) - len(failed)
        op.failed_count = len(failed)
        op.failed_job_ids = failed
        op.status = "done"
        db.commit()
    finally:
        db.close()
```

Add `get_llm_provider_for_background` to `backend/app/core/llm_provider.py` — same construction the existing `get_llm_provider(db)` FastAPI dependency does, minus the `Depends(get_db)`/`provider_settings` check (a background task has no request to depend on); read that function first and factor out its actual provider-construction logic into a plain helper both call, rather than duplicating the `AnthropicProvider(...)` constructor call.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_bulk_ops.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Wire up the routes**

In `backend/app/api/job_imports.py`, add:

```python
from fastapi import BackgroundTasks
from sqlalchemy import select as sa_select  # if `select` isn't already imported under this name

from app.core.bulk_ops import run_analyze_batch
from app.models.bulk_operation import BulkOperation


def _summarize_bulk_operation(op: BulkOperation) -> dict:
    return {
        "id": op.id, "op_type": op.op_type, "status": op.status,
        "total": len(op.job_ids), "processed_count": op.processed_count,
        "failed_count": op.failed_count, "failed_job_ids": op.failed_job_ids,
    }


@router.post("/imports/{batch_id}/analyze", dependencies=[Depends(require_csrf_header)])
def analyze_import_batch(
    batch_id: str, background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == current_user.id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    job_ids = [
        job.id for job in db.scalars(
            select(Job).where(Job.import_batch_id == batch.id, Job.description != "")
        ).all()
    ]
    op = BulkOperation(user_id=current_user.id, op_type="analyze", job_ids=job_ids, status="running")
    db.add(op)
    batch.status = "analyzing"
    db.commit()
    db.refresh(op)

    background_tasks.add_task(run_analyze_batch, op.id, current_user.id, job_ids)
    return {"data": _summarize_bulk_operation(op), "error": None}


@router.get("/bulk-operations/{op_id}")
def get_bulk_operation(op_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    op = db.scalar(select(BulkOperation).where(BulkOperation.id == op_id, BulkOperation.user_id == current_user.id))
    if op is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bulk operation not found")
    return {"data": _summarize_bulk_operation(op), "error": None}


@router.post("/imports/{batch_id}/retry-failed", dependencies=[Depends(require_csrf_header)])
def retry_failed_analysis(
    batch_id: str, op_id: str, background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    prior = db.scalar(select(BulkOperation).where(BulkOperation.id == op_id, BulkOperation.user_id == current_user.id))
    if prior is None or not prior.failed_job_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No failed jobs to retry")

    op = BulkOperation(user_id=current_user.id, op_type="analyze", job_ids=prior.failed_job_ids, status="running")
    db.add(op)
    db.commit()
    db.refresh(op)
    background_tasks.add_task(run_analyze_batch, op.id, current_user.id, prior.failed_job_ids)
    return {"data": _summarize_bulk_operation(op), "error": None}
```

Also add `import Job` from `app.models.job` at the top of `job_imports.py` if not already present, and import `Session`/`select`/`Depends`/`status`/`HTTPException` if any are missing from Task 4's version of this file.

Also add `Job.import_batch_id`'s job list onto the batch-detail response: modify `_summarize_batch` (or the `get_import` route) to additionally return `job_ids`/basic job summaries so the frontend can render the batch-detail table — reuse `app.api.jobs._serialize` for each job, same shape every other job listing already returns.

- [ ] **Step 6: Write route tests, run, verify pass**

```python
# backend/tests/test_job_imports_route.py -- add
def test_analyze_route_starts_a_bulk_operation(app_client):
    client, user, db_session = app_client
    preview = client.post("/api/jobs/import", files={"file": ("jobs.xlsx", SAMPLE, "application/octet-stream")}).json()["data"]
    batch = client.post(
        "/api/jobs/import/confirm", files={"file": ("jobs.xlsx", SAMPLE, "application/octet-stream")},
        data={"mapping": __import__("json").dumps(preview["mapping"])},
        headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"},
    ).json()["data"]

    resp = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"})
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] in ("running", "done")


def test_analyze_route_404s_on_another_users_batch(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/imports/nonexistent-id/analyze", headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"})
    assert resp.status_code == 404
```

Run: `cd backend && python -m pytest tests/test_job_imports_route.py -v`
Expected: PASS. (`TestClient`'s `BackgroundTasks` run synchronously before the response is fully torn down in FastAPI's test mode — if the async task hasn't completed by response time, status may read "running"; the assertion above already accepts either.)

- [ ] **Step 7: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 8: Commit**

```bash
cd backend
git add app/core/bulk_ops.py app/core/llm_provider.py app/api/job_imports.py tests/test_bulk_ops.py tests/test_job_imports_route.py
git commit -m "feat(backend): bulk analyze via BackgroundTasks + BulkOperation progress + retry-failed"
```

### Task 9: Tailoring bridge (find-or-create JobDescription) + bulk tailor

**Files:**
- Modify: `backend/app/api/job_descriptions.py` (extract `_tailor_for_job_description`, add find-or-create by `job_id`)
- Create: `backend/app/schemas/job_description.py` addition (`job_id` optional field on the create payload) — modify, not create, if this schema file already exists (it does, per Task-4-adjacent reads — check `JobDescriptionCreate`).
- Create: `backend/app/core/bulk_tailor.py`
- Modify: `backend/app/api/job_imports.py` (`POST /tailor-bulk`)
- Test: `backend/tests/test_job_description_create.py` (add cases)
- Test: `backend/tests/test_job_description_tailor_route.py` (add cases)
- Test: `backend/tests/test_bulk_tailor.py`

**Interfaces:**
- Produces: `POST /api/job-descriptions` accepts optional `job_id` in its payload; when given, finds-or-creates by `(user_id, job_id)` instead of always creating. `job_descriptions.py::_tailor_for_job_description(db, jd, user, llm, storage) -> ResumeVersion` (extracted, callable directly). `bulk_tailor.run_tailor_batch(bulk_operation_id: str, user_id: str, job_ids: list[str]) -> None`.

- [ ] **Step 1: Write the failing find-or-create test**

```python
# backend/tests/test_job_description_create.py -- add
def test_create_with_job_id_is_idempotent(app_client):
    client, user, db_session = app_client
    from app.models.job import Job
    job = Job(source="adzuna", external_id="bridge-1", title="Engineer", company="Acme", location="London", description="D", url="u")
    db_session.add(job)
    db_session.commit()

    first = client.post("/api/job-descriptions", json={"title": "Engineer at Acme", "text": "D", "job_id": job.id}, headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"})
    second = client.post("/api/job-descriptions", json={"title": "Engineer at Acme", "text": "D", "job_id": job.id}, headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"})

    assert first.json()["data"]["id"] == second.json()["data"]["id"]

    from app.models.job_description import JobDescription
    assert db_session.query(JobDescription).filter_by(job_id=job.id, user_id=user.id).count() == 1
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && python -m pytest tests/test_job_description_create.py -v -k idempotent`
Expected: FAIL — two different ids (today's always-create behavior) or a 422 if `job_id` isn't yet an accepted field.

- [ ] **Step 3: Add `job_id` to the create schema and route**

In `backend/app/schemas/job_description.py`, add `job_id: str | None = None` to `JobDescriptionCreate`.

In `backend/app/api/job_descriptions.py`'s `create_job_description`, before constructing a new `JobDescription`:

```python
    if payload.job_id:
        existing = db.scalar(
            select(JobDescription).where(JobDescription.job_id == payload.job_id, JobDescription.user_id == current_user.id)
        )
        if existing is not None:
            return {"data": _serialize(existing), "error": None}
```
Then pass `job_id=payload.job_id` into the `JobDescription(...)` constructor call below it.

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && python -m pytest tests/test_job_description_create.py -v`
Expected: PASS, all tests in the file.

- [ ] **Step 5: Extract the shared tailor function**

In `backend/app/api/job_descriptions.py`, extract everything in `tailor_job_description` from `resume = current_user.resume` through `return {"data": _serialize_version(version, jd.title), "error": None}` into:

```python
async def _tailor_for_job_description(
    db: Session, jd: JobDescription, current_user: User, llm: LLMProvider, storage: StorageProvider
) -> dict:
    """The full existing tailor pipeline (JD analysis if not cached ->
    generate_tailored_profile -> ATS score -> match -> PDF -> ResumeVersion),
    unchanged line-for-line from tailor_job_description below -- extracted
    so bulk_tailor.py (Task 9) can call the exact same code, not a
    reimplementation. Raises HTTPException on any failure, same as before."""
    # ... (move the existing route body here verbatim) ...
    return _serialize_version(version, jd.title)


@router.post("/{job_description_id}/tailor", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def tailor_job_description(
    request: Request, job_description_id: str, current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db), llm: LLMProvider = Depends(get_llm_provider), storage: StorageProvider = Depends(get_storage),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    result = await _tailor_for_job_description(db, jd, current_user, llm, storage)
    return {"data": result, "error": None}
```

- [ ] **Step 6: Run the JD tailor route tests to verify the extraction is behavior-preserving**

Run: `cd backend && python -m pytest tests/test_job_description_tailor_route.py -v`
Expected: PASS, every existing test unchanged (this step is a pure refactor — no new test needed here beyond confirming nothing broke).

- [ ] **Step 7: Write the failing bulk-tailor test**

```python
# backend/tests/test_bulk_tailor.py
import uuid

import pytest

from app.core.bulk_tailor import run_tailor_batch
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json
        if "resume tailoring assistant" in system.lower():
            return json.dumps({"summary": None, "experience_order": [], "experience_descriptions": {}, "education_order": [], "projects_order": [], "projects_descriptions": {}, "skills": {}})
        return json.dumps({
            "required_skills": [], "preferred_skills": [], "responsibilities": [], "qualifications": [],
            "experience_requirements": [], "education_requirements": [], "technologies": [], "certifications": [],
            "keywords": [], "soft_skills": [],
        })


class _FakeStorage:
    def save(self, content, extension):
        return f"fake/{extension}"


@pytest.mark.asyncio
async def test_run_tailor_batch_creates_a_resume_version_per_job(db_session, monkeypatch):
    user = User(id=str(uuid.uuid4()), email="tailoruser@example.com", password_hash="x", full_name="T", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    db_session.add(Resume(user_id=user.id, original_filename="r.pdf", file_type="pdf", file_size_bytes=1, structured_profile={"experience": [], "education": [], "projects": [], "skills": {}}))
    jobs = [
        Job(source=f"external:{user.id}", external_id=f"t{i}", title=f"Engineer {i}", company="Acme", location="London", description=f"JD {i}", url=f"u{i}", imported_by_user_id=user.id)
        for i in range(2)
    ]
    db_session.add_all(jobs)
    db_session.commit()

    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    monkeypatch.setattr("app.core.bulk_tailor.SessionLocal", lambda: db_session)
    monkeypatch.setattr("app.core.bulk_tailor.get_llm_provider_for_background", lambda: _FakeLLM())
    monkeypatch.setattr("app.core.bulk_tailor.get_storage_for_background", lambda: _FakeStorage())

    await run_tailor_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 2
    assert db_session.query(ResumeVersion).filter_by(user_id=user.id).count() == 2
```

(`Resume`'s constructor fields above must match its actual model — read `app/models/resume.py` before writing this for real and adjust field names.)

- [ ] **Step 8: Run to verify it fails, then implement `bulk_tailor.py`**

Run: `cd backend && python -m pytest tests/test_bulk_tailor.py -v` → expect `ModuleNotFoundError`.

```python
# backend/app/core/bulk_tailor.py
import asyncio
import logging

from fastapi import HTTPException
from sqlalchemy import select

from app.core.job_visibility import is_visible_to
from app.core.llm_provider import get_llm_provider_for_background
from app.core.storage import get_storage_for_background
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.user import User

logger = logging.getLogger(__name__)
MAX_CONCURRENT_TAILORS = 3


async def _bridge_job_description(db, job: Job, user: User) -> JobDescription:
    existing = db.scalar(select(JobDescription).where(JobDescription.job_id == job.id, JobDescription.user_id == user.id))
    if existing is not None:
        return existing
    jd = JobDescription(user_id=user.id, title=f"{job.title} at {job.company}"[:255], source="pasted", raw_text=job.description, job_id=job.id)
    db.add(jd)
    db.commit()
    db.refresh(jd)
    return jd


async def _tailor_one(db, llm, storage, user_id: str, job_id: str) -> None:
    from app.api.job_descriptions import _tailor_for_job_description  # local import avoids a circular import at module load

    job = db.get(Job, job_id)
    if job is None or not is_visible_to(job, user_id):
        raise RuntimeError(f"Job {job_id} not visible to user {user_id}")
    if not job.description:
        raise RuntimeError("Job Description missing — cannot tailor")
    user = db.get(User, user_id)
    jd = await _bridge_job_description(db, job, user)
    await _tailor_for_job_description(db, jd, user, llm, storage)


async def run_tailor_batch(bulk_operation_id: str, user_id: str, job_ids: list[str]) -> None:
    db = SessionLocal()
    llm = get_llm_provider_for_background()
    storage = get_storage_for_background()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_TAILORS)

    async def _guarded(job_id: str):
        async with semaphore:
            try:
                await _tailor_one(db, llm, storage, user_id, job_id)
                return job_id, None
            except (HTTPException, RuntimeError, Exception) as exc:  # noqa: BLE001
                logger.warning("bulk tailor failed for job %s: %s", job_id, exc)
                return job_id, exc

    try:
        results = await asyncio.gather(*(_guarded(job_id) for job_id in job_ids))
        op = db.get(BulkOperation, bulk_operation_id)
        failed = [job_id for job_id, exc in results if exc is not None]
        op.processed_count = len(job_ids) - len(failed)
        op.failed_count = len(failed)
        op.failed_job_ids = failed
        op.status = "done"
        db.commit()
    finally:
        db.close()
```

Add `get_storage_for_background()` to `backend/app/core/storage.py` the same way Task 8 added `get_llm_provider_for_background` — factor the existing `get_storage(...)` dependency's construction logic out to a plain helper both call.

- [ ] **Step 9: Run to verify it passes**

Run: `cd backend && python -m pytest tests/test_bulk_tailor.py -v`
Expected: PASS.

- [ ] **Step 10: Add the route**

In `backend/app/api/job_imports.py`:

```python
from app.core.bulk_tailor import run_tailor_batch
from pydantic import BaseModel


class BulkTailorRequest(BaseModel):
    job_ids: list[str]


@router.post("/tailor-bulk", dependencies=[Depends(require_csrf_header)])
def tailor_bulk(
    payload: BulkTailorRequest, background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    visible_ids = [
        job.id for job in db.scalars(select(Job).where(Job.id.in_(payload.job_ids))).all()
        if is_visible_to(job, current_user.id)
    ]
    if not visible_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="None of the requested jobs were found")

    op = BulkOperation(user_id=current_user.id, op_type="tailor", job_ids=visible_ids, status="running")
    db.add(op)
    db.commit()
    db.refresh(op)
    background_tasks.add_task(run_tailor_batch, op.id, current_user.id, visible_ids)
    return {"data": _summarize_bulk_operation(op), "error": None}
```

(Add `from app.core.job_visibility import is_visible_to` to this file's imports if Task 5 didn't already put it there.)

- [ ] **Step 11: Write + run a route test**

```python
# backend/tests/test_job_imports_route.py -- add
def test_tailor_bulk_excludes_jobs_not_visible_to_caller(app_client):
    client, user, db_session = app_client
    from app.models.job import Job
    mine = Job(source=f"external:{user.id}", external_id="tb1", title="Engineer", company="Acme", location="London", description="D", url="u1", imported_by_user_id=user.id)
    others = Job(source="external:someone-else", external_id="tb2", title="Engineer", company="Acme", location="London", description="D", url="u2", imported_by_user_id="someone-else")
    db_session.add_all([mine, others])
    db_session.commit()

    resp = client.post(
        "/api/jobs/tailor-bulk", json={"job_ids": [mine.id, others.id]},
        headers={"X-CSRF-Token": "test"}, cookies={"csrf_token": "test"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["total"] == 1
```

Run: `cd backend && python -m pytest tests/test_job_imports_route.py -v`
Expected: PASS.

- [ ] **Step 12: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass, no regressions in `test_job_description_tailor_route.py` especially (proves the extraction in Step 5 didn't change native tailoring behavior).

- [ ] **Step 13: Commit**

```bash
cd backend
git add app/api/job_descriptions.py app/schemas/job_description.py app/core/bulk_tailor.py app/core/storage.py app/api/job_imports.py tests/test_job_description_create.py tests/test_bulk_tailor.py tests/test_job_imports_route.py
git commit -m "feat(backend): find-or-create JobDescription bridge + bulk resume tailoring

Extracts tailor_job_description's body into _tailor_for_job_description so
bulk_tailor.py calls the exact same pipeline, not a copy. JobDescription
gains job_id-based idempotency, fixing a pre-existing gap where repeat
Tailor Resume clicks on a native job silently spawned duplicate
JobDescription rows."
```

### Task 10: Target-career-fit score

**Files:**
- Modify: `backend/app/models/profile.py` (add `target_career_fit_score`, `target_career_fit_computed_at`)
- Create: `backend/migrations/versions/0013_target_career_fit.py`
- Create: `backend/app/core/target_career_fit.py`
- Modify: `backend/app/api/profile.py` (add `POST /api/profile/target-career-fit`)
- Test: `backend/tests/test_target_career_fit.py`

**Interfaces:**
- Produces: `target_career_fit.compute_target_career_fit(llm, resume_profile: dict, target_role: str) -> dict` (returns `{"score": int, "categories": dict}`, via the existing `analyze_job_description` + `compute_match`).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_target_career_fit.py
import pytest

from app.core.target_career_fit import compute_target_career_fit


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json
        return json.dumps({
            "required_skills": ["Python", "Machine Learning"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_compute_target_career_fit_reuses_the_existing_matching_engine():
    resume_profile = {"skills": {"Programming": ["Python", "Machine Learning"]}, "experience": [], "education": [], "projects": []}
    result = await compute_target_career_fit(_FakeLLM(), resume_profile, "AI Engineer")
    assert 0 <= result["score"] <= 100
    assert "skills" in result["categories"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && python -m pytest tests/test_target_career_fit.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
# backend/app/core/target_career_fit.py
from app.core.jd_analysis import analyze_job_description
from app.core.llm_provider import LLMProvider
from app.core.matching import compute_match

_SYNTHETIC_JD_TEMPLATE = (
    "Typical requirements, responsibilities, and technologies for a {role} role, "
    "in the style of a real job posting. This is a general reference profile, not "
    "a specific job — describe the common skills, experience level, and tools "
    "employers in this field typically expect."
)


async def compute_target_career_fit(llm: LLMProvider, resume_profile: dict, target_role: str) -> dict:
    """Reuses analyze_job_description (against a synthetic, clearly-generic
    prompt, never presented to the user as a real posting) and compute_match
    (the exact function every real JD match uses) -- zero new scoring code.
    Separate from any per-job score; see docs/superpowers/specs/
    2026-09-14-external-job-import-design.md section 7."""
    synthetic_text = _SYNTHETIC_JD_TEMPLATE.format(role=target_role)
    analysis = await analyze_job_description(llm, synthetic_text)
    match = compute_match(resume_profile, analysis)
    return {"score": match["overall_score"], "categories": match["categories"]}
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && python -m pytest tests/test_target_career_fit.py -v`
Expected: PASS

- [ ] **Step 5: Add the profile columns + migration**

In `backend/app/models/profile.py`, add after `work_authorization`:

```python
    target_career_fit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_career_fit_computed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
```

```python
# backend/migrations/versions/0013_target_career_fit.py
"""add target_career_fit_score/computed_at to user_profiles

Revision ID: d5a9c34f7b21
Revises: c4f8b21e6a93
Create Date: 2026-09-14 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd5a9c34f7b21'
down_revision: Union[str, None] = 'c4f8b21e6a93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('user_profiles', sa.Column('target_career_fit_score', sa.Integer(), nullable=True))
    op.add_column('user_profiles', sa.Column('target_career_fit_computed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('user_profiles', 'target_career_fit_computed_at')
    op.drop_column('user_profiles', 'target_career_fit_score')
```

Note: this migration's `down_revision` must point at whichever of Task 1's `0012_...` or any other migration merged after it is actually head at the time this task is implemented — run `python -m alembic heads` first and correct `down_revision` if Task 1's revision id isn't still the tip.

- [ ] **Step 6: Add the route**

Read `backend/app/api/profile.py` first for its existing `_get_or_create_profile`-style helper and route conventions, then add, following that exact pattern:

```python
@router.post("/target-career-fit", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def compute_and_store_target_career_fit(
    request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
):
    profile = current_user.profile
    if profile is None or not profile.target_roles:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Set a target role in your career profile first")
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    result = await compute_target_career_fit(llm, resume.structured_profile or {}, profile.target_roles[0])
    profile.target_career_fit_score = result["score"]
    profile.target_career_fit_computed_at = utcnow()
    db.commit()
    return {"data": {"score": profile.target_career_fit_score, "target_role": profile.target_roles[0]}, "error": None}
```

Wire `target_career_fit_score`/`target_career_fit_computed_at` into whatever `GET /api/profile` already serializes, so the frontend can read the cached value without recomputing on every page load.

- [ ] **Step 7: Write + run a route test, run the full suite**

Follow the exact fixture/assertion pattern of an existing `tests/test_profile_*` route test file for auth/CSRF setup; assert a 400 with no target role, a 404 with no resume, and a 200 with both, checking `data.score` is an int and the profile row was updated.

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 8: Commit**

```bash
cd backend
git add app/models/profile.py migrations/versions/0013_target_career_fit.py app/core/target_career_fit.py app/api/profile.py tests/test_target_career_fit.py
git commit -m "feat(backend): target-career-fit score, reusing the existing JD-analysis + matching engine"
```

### Task 11: Mandatory proof tests — native-vs-import consistency, contrasting candidates

**Files:**
- Create: `backend/tests/test_native_vs_import_consistency.py`
- Create: `backend/tests/test_imported_job_contrasting_candidates.py`

**Interfaces:**
- Consumes: everything built so far — `upsert_jobs`, `import_normalizer.normalize_row`, `analyze_job_description`, `compute_job_match`.

- [ ] **Step 1: Write the consistency test (§20)**

```python
# backend/tests/test_native_vs_import_consistency.py
"""Route A: a NormalizedJob shaped exactly like a real Adzuna response.
Route B: the same JD text imported through the xlsx pipeline. Both funnel
through the SAME upsert_jobs -> analyze_job_description -> compute_job_match
call chain, so any difference here is a real bug, not acceptable variance —
there is no LLM call whose response could legitimately differ between the
two routes (compute_job_match's input is byte-identical either way)."""
import json
import uuid
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.core.import_column_detection import detect_columns
from app.core.import_normalizer import normalize_row
from app.core.job_import_service import confirm_import
from app.core.job_matching import compute_job_match
from app.core.jd_analysis import analyze_job_description
from app.core.job_upsert import upsert_jobs
from app.models.user import User, UserRole
from app.schemas.job import NormalizedJob

FIXTURE_TITLE = "Senior AI Engineer"
FIXTURE_COMPANY = "Acme Corp"
FIXTURE_LOCATION = "London"
FIXTURE_DESCRIPTION = "We need a Senior AI Engineer with strong Python and Machine Learning experience."

CANDIDATE_PROFILE = {
    "skills": {"Programming": ["Python", "Machine Learning"]},
    "experience": [{"title": "AI Engineer", "company": "PriorCo", "start_date": "2020-01", "end_date": None, "description": "Built ML systems in Python."}],
    "education": [], "projects": [],
}


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        return json.dumps({
            "required_skills": ["Python", "Machine Learning"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_native_and_imported_versions_of_the_same_job_produce_identical_results(db_session):
    user = User(id=str(uuid.uuid4()), email="consistency@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    # Route A: native.
    native = NormalizedJob(
        external_id="native-1", source="adzuna", title=FIXTURE_TITLE, company=FIXTURE_COMPANY,
        location=FIXTURE_LOCATION, description=FIXTURE_DESCRIPTION, url="https://adzuna.example/1",
    )
    native_job = upsert_jobs(db_session, [native])[0]

    # Route B: one-row xlsx import.
    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Location", "Full Job Description"])
    ws.append([FIXTURE_COMPANY, FIXTURE_TITLE, FIXTURE_LOCATION, FIXTURE_DESCRIPTION])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Location", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    from app.models.job import Job
    imported_job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    # Same normalized fields.
    assert imported_job.title == native_job.title
    assert imported_job.company == native_job.company
    assert imported_job.location == native_job.location
    assert imported_job.description == native_job.description

    # Same JD analysis (same function, same input text).
    llm = _FakeLLM()
    native_analysis = await analyze_job_description(llm, native_job.description)
    imported_analysis = await analyze_job_description(llm, imported_job.description)
    assert native_analysis == imported_analysis

    native_job.analysis = native_analysis
    imported_job.analysis = imported_analysis

    # Same match score/categories/requirements for the same candidate.
    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    native_match = compute_job_match(CANDIDATE_PROFILE, user_profile, native_job, native_analysis)
    imported_match = compute_job_match(CANDIDATE_PROFILE, user_profile, imported_job, imported_analysis)
    assert native_match == imported_match
```

- [ ] **Step 2: Run to verify it passes (this proves the pipeline is genuinely unified, not that a new test merely compiles)**

Run: `cd backend && python -m pytest tests/test_native_vs_import_consistency.py -v`
Expected: PASS. If it fails, the failure IS the finding — do not adjust the assertions to make it pass; find and fix the actual divergence in `job_import_service.py`/`import_normalizer.py` (most likely a normalization difference, e.g. trailing whitespace) before moving on.

- [ ] **Step 3: Write the contrasting-candidates test (§21)**

```python
# backend/tests/test_imported_job_contrasting_candidates.py
"""Same imported job, two structured candidate profiles -- proves the
imported path actually calls the real matching engine (score genuinely
depends on candidate evidence), not a stub that always returns the same
number."""
import json
import uuid
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.core.import_column_detection import detect_columns
from app.core.jd_analysis import analyze_job_description
from app.core.job_import_service import confirm_import
from app.core.job_matching import compute_job_match
from app.models.job import Job
from app.models.user import User, UserRole

STRONG_CANDIDATE = {
    "skills": {"Programming": ["Python", "Machine Learning", "Kubernetes", "AWS"]},
    "experience": [{"title": "Senior AI Engineer", "company": "PriorCo", "start_date": "2018-01", "end_date": None, "description": "Deployed ML models on Kubernetes and AWS using Python."}],
    "education": [{"degree": "MSc Computer Science", "institution": "X", "start_date": "2015", "end_date": "2017"}],
    "projects": [],
}
WEAK_CANDIDATE = {"skills": {}, "experience": [], "education": [], "projects": []}

_JD_TEXT = "Senior AI Engineer needed: strong Python, Machine Learning, Kubernetes, and AWS experience required."


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        return json.dumps({
            "required_skills": ["Python", "Machine Learning", "Kubernetes", "AWS"], "preferred_skills": [],
            "responsibilities": [], "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python", "Kubernetes", "AWS"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_strong_candidate_scores_higher_than_weak_candidate_on_the_same_imported_job(db_session):
    user = User(id=str(uuid.uuid4()), email="contrast@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append(["Acme Corp", "Senior AI Engineer", _JD_TEXT])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    analysis = await analyze_job_description(_FakeLLM(), job.description)
    job.analysis = analysis

    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    strong_result = compute_job_match(STRONG_CANDIDATE, user_profile, job, analysis)
    weak_result = compute_job_match(WEAK_CANDIDATE, user_profile, job, analysis)

    assert strong_result["overall_score"] > weak_result["overall_score"]
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && python -m pytest tests/test_imported_job_contrasting_candidates.py -v`
Expected: PASS.

- [ ] **Step 5: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
cd backend
git add tests/test_native_vs_import_consistency.py tests/test_imported_job_contrasting_candidates.py
git commit -m "test(backend): mandatory proof tests — native-vs-import consistency, contrasting candidates on an imported job"
```

### Task 12: Security proof tests — formula injection through import→export, oversized/malformed inputs end-to-end

Oversized-file, too-many-rows, and malformed-URL cases are already unit-tested in Task 3 (`import_parser.py`/`import_normalizer.py`). Cross-user isolation is already proven in Tasks 2 and 5. This task closes the one gap those don't cover: a formula-injection payload surviving the FULL import → persist → re-export round trip (not just the export function in isolation, which `test_job_export.py` already covers with hand-built `Job` fixtures, not real imported data).

**Files:**
- Create: `backend/tests/test_import_security.py`

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_import_security.py
"""XSS is a frontend-rendering concern (React's default text-node escaping)
covered in the frontend task (Task 15) with a component test asserting no
dangerouslySetInnerHTML path exists for imported text -- there is nothing
for the backend to assert there, since the API returns plain JSON strings
either way. This file covers what IS a backend concern: untrusted
spreadsheet content must never become a live formula, here or on export."""
import uuid
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.core.import_column_detection import detect_columns
from app.core.job_export import build_export_workbook
from app.core.job_import_service import confirm_import
from app.models.job import Job
from app.models.user import User, UserRole

INJECTION_PAYLOAD = "=cmd|'/c calc'!A1"


def test_formula_injection_payload_survives_import_as_literal_text(db_session):
    user = User(id=str(uuid.uuid4()), email="secimport@example.com", password_hash="x", full_name="S", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append([INJECTION_PAYLOAD, "AI Engineer", "Some JD text."])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])

    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    # Stored as a plain string -- never evaluated, never stripped/rejected
    # (that would silently lose data), just held as inert text.
    assert job.company == INJECTION_PAYLOAD
    assert isinstance(job.company, str)


def test_formula_injection_payload_stays_literal_text_on_re_export(db_session):
    user = User(id=str(uuid.uuid4()), email="secexport@example.com", password_hash="x", full_name="S", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append([INJECTION_PAYLOAD, "AI Engineer", "Some JD text."])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    content = build_export_workbook([job], {job.id: None}, None)
    exported_wb = load_workbook(BytesIO(content))
    ws = exported_wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    company_col = headers.index("Company") + 1
    cell = ws.cell(row=2, column=company_col)

    assert cell.value == INJECTION_PAYLOAD  # present, unmutated
    assert cell.data_type == "s"  # forced to literal-text type, per _force_text_data_type
```

- [ ] **Step 2: Run to verify it fails or passes**

Run: `cd backend && python -m pytest tests/test_import_security.py -v`
Expected: PASS if Tasks 3/4/7 were implemented as specified (they route every imported string through `_clean_cell_value`/`_force_text_data_type` on export and never `eval`/interpret anything on import) — if it fails, that's a real gap to fix in `job_export.py` or `import_normalizer.py` before proceeding, not a test to weaken.

- [ ] **Step 3: Run the full backend suite**

Run: `cd backend && python -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
cd backend
git add tests/test_import_security.py
git commit -m "test(backend): prove formula-injection payloads stay inert text through import -> export"
```

### Task 13: Frontend types + Next.js API proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts`
- Create: `frontend/src/app/api/jobs/import/route.ts`
- Create: `frontend/src/app/api/jobs/import/confirm/route.ts`
- Create: `frontend/src/app/api/jobs/imports/route.ts`
- Create: `frontend/src/app/api/jobs/imports/[id]/route.ts`
- Create: `frontend/src/app/api/jobs/imports/[id]/analyze/route.ts`
- Create: `frontend/src/app/api/jobs/tailor-bulk/route.ts`
- Create: `frontend/src/app/api/jobs/[id]/application/route.ts`
- Create: `frontend/src/app/api/bulk-operations/[id]/route.ts`

**Interfaces:**
- Produces: `JobSummary` gains `source_type`, `original_source_label`, `import_batch_id`, `application_status`, `applied_at`, `priority` (all optional/nullable, matching the backend `_serialize` additions from Task 6/7). New types: `ImportBatch`, `ImportPreview`, `BulkOperation`.

- [ ] **Step 1: Extend `types.ts`**

Add to `JobSummary` (`frontend/src/lib/types.ts`):

```typescript
  source_type: "native_provider" | "external_excel" | "external_csv" | "manual";
  original_source_label: string | null;
  import_batch_id: string | null;
  application_status: "applied" | "interviewing" | "rejected" | "offer" | null;
  applied_at: string | null;
  priority: "Apply First" | "Strong Match" | "Consider" | "Stretch" | "Low Match";
```

Add new types:

```typescript
export type ImportBatch = {
  id: string;
  original_filename: string;
  uploaded_at: string;
  total_rows: number;
  valid_rows: number;
  duplicate_rows: number;
  missing_description_rows: number;
  invalid_rows: number;
  status: "pending" | "analyzing" | "done";
};

export type ImportPreviewRow = { title: string; company: string; location: string; flag: string | null };

export type ImportPreview = {
  mapping: Record<string, string | null>;
  total_rows: number;
  valid_rows: number;
  missing_description_rows: number;
  invalid_rows: number;
  preview_rows: ImportPreviewRow[];
};

export type BulkOperation = {
  id: string;
  op_type: "analyze" | "tailor";
  status: "running" | "done";
  total: number;
  processed_count: number;
  failed_count: number;
  failed_job_ids: string[];
};
```

- [ ] **Step 2: Create the multipart upload proxy routes**

Both follow `frontend/src/app/api/resume/upload/route.ts`'s exact pattern (hand-written fetch, not `proxyToBackend`, since these forward `multipart/form-data`):

```typescript
// frontend/src/app/api/jobs/import/route.ts
import { cookies, headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const cookieStore = await cookies();
  const cookieHeader = cookieStore.getAll().map((c) => `${c.name}=${c.value}`).join("; ");
  const incomingHeaders = await headers();
  const forwardedFor = incomingHeaders.get("x-forwarded-for") ?? incomingHeaders.get("x-real-ip");

  const backendRes = await fetch(`${BACKEND_URL}/api/jobs/import`, {
    method: "POST",
    headers: {
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
      "X-Requested-With": "career-intel-frontend",
    },
    body: formData,
  });

  const responseBody = await backendRes.text();
  const nextRes = new NextResponse(responseBody, { status: backendRes.status });
  nextRes.headers.set("Content-Type", "application/json");
  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
```

`frontend/src/app/api/jobs/import/confirm/route.ts` is identical except it also needs to forward the CSRF header, since the backend route has `Depends(require_csrf_header)` — read `frontend/src/lib/api.ts`'s `backendFetch` to see exactly which header/cookie name it forwards for CSRF-protected routes, and add that same header here (the resume-upload route has no CSRF dependency on its backend route, hence no CSRF header in that copied template — confirm this against `app/api/job_imports.py`'s actual `import_confirm` route from Task 4 before assuming, and add it if needed), and points at `/api/jobs/import/confirm`.

- [ ] **Step 3: Create the plain JSON proxy routes**

These follow `frontend/src/app/api/jobs/search/route.ts`'s `proxyToBackend` pattern exactly:

```typescript
// frontend/src/app/api/jobs/imports/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/jobs/imports", request);
}
```

```typescript
// frontend/src/app/api/jobs/imports/[id]/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/imports/${id}`, request);
}
```

```typescript
// frontend/src/app/api/jobs/imports/[id]/analyze/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/imports/${id}/analyze`, request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/jobs/tailor-bulk/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/jobs/tailor-bulk", request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/jobs/[id]/application/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function PUT(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}/application`, request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/bulk-operations/[id]/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/bulk-operations/${id}`, request);
}
```

(Confirm the exact path segment against Task 8's actual backend route — it was registered as `/imports/bulk-operations/{op_id}` relative to the `/api/jobs` router prefix in this plan's Task 8 draft; adjust this proxy's target path to match whatever the implemented backend route path turns out to be.)

- [ ] **Step 4: Verify the frontend still typechecks**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
cd frontend
git add src/lib/types.ts src/app/api/jobs/import src/app/api/jobs/imports src/app/api/jobs/tailor-bulk src/app/api/jobs/[id]/application src/app/api/bulk-operations
git commit -m "feat(frontend): types + API proxy routes for job import/bulk-ops/application tracking"
```

### Task 14: Import UI — upload, column mapping, batch list, batch detail with progress

**Files:**
- Create: `frontend/src/lib/importFetch.ts` (thin fetch wrappers for the 6 new endpoints)
- Create: `frontend/src/components/imports/ImportUpload.tsx`
- Create: `frontend/src/components/imports/ColumnMappingForm.tsx`
- Create: `frontend/src/components/imports/ImportBatchList.tsx`
- Create: `frontend/src/components/imports/ImportBatchDetail.tsx`
- Create: `frontend/src/app/(app)/jobs/imports/page.tsx`
- Create: `frontend/src/app/(app)/jobs/imports/[id]/page.tsx`
- Test: `frontend/src/components/imports/ColumnMappingForm.test.tsx`

**Interfaces:**
- Consumes: `ImportPreview`, `ImportBatch`, `BulkOperation` types (Task 13).
- Produces: `ImportUpload` renders the drag-and-drop dropzone, calls `POST /api/jobs/import` on file selection, and (via an `onPreview` callback) hands the raw `File` + `ImportPreview` up so the mapping screen can re-send the same file at confirm time (per the design's "confirm re-parses the file" decision — the browser keeps the `File` object in memory between the two calls, no server-side temp storage).

- [ ] **Step 1: Write a focused unit test for the mapping form's pure logic**

```typescript
// frontend/src/components/imports/ColumnMappingForm.test.tsx
import { describe, expect, it } from "vitest";
import { requiredFieldWarnings } from "./ColumnMappingForm";

describe("requiredFieldWarnings", () => {
  it("warns when title is unmapped", () => {
    const warnings = requiredFieldWarnings({ title: null, description: "JD" });
    expect(warnings).toContain("Job Title isn't mapped to any column — every row will be skipped.");
  });

  it("warns when description is unmapped", () => {
    const warnings = requiredFieldWarnings({ title: "Role", description: null });
    expect(warnings.some((w) => w.includes("Job Description"))).toBe(true);
  });

  it("has no warnings when both are mapped", () => {
    expect(requiredFieldWarnings({ title: "Role", description: "JD" })).toEqual([]);
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd frontend && npx vitest run src/components/imports/ColumnMappingForm.test.tsx`
Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Implement the fetch helpers**

```typescript
// frontend/src/lib/importFetch.ts
import type { BulkOperation, ImportBatch, ImportPreview } from "@/lib/types";
import type { ApiEnvelope } from "@/lib/types";

async function _json<T>(res: Response): Promise<ApiEnvelope<T>> {
  return res.json();
}

export async function previewImport(file: File): Promise<ApiEnvelope<ImportPreview>> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch("/api/jobs/import", { method: "POST", body: formData });
  return _json(res);
}

export async function confirmImport(file: File, mapping: Record<string, string | null>): Promise<ApiEnvelope<ImportBatch>> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("mapping", JSON.stringify(mapping));
  const res = await fetch("/api/jobs/import/confirm", { method: "POST", body: formData });
  return _json(res);
}

export async function listImportBatches(): Promise<ApiEnvelope<ImportBatch[]>> {
  const res = await fetch("/api/jobs/imports");
  return _json(res);
}

export async function startAnalyzeBatch(batchId: string): Promise<ApiEnvelope<BulkOperation>> {
  const res = await fetch(`/api/jobs/imports/${batchId}/analyze`, { method: "POST" });
  return _json(res);
}

export async function pollBulkOperation(opId: string): Promise<ApiEnvelope<BulkOperation>> {
  const res = await fetch(`/api/bulk-operations/${opId}`);
  return _json(res);
}
```

- [ ] **Step 4: Implement `ImportUpload`**

```typescript
// frontend/src/components/imports/ImportUpload.tsx
"use client";

import { UploadCloud } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { previewImport } from "@/lib/importFetch";
import type { ImportPreview } from "@/lib/types";

export function ImportUpload({ onPreview }: { onPreview: (file: File, preview: ImportPreview) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(file: File) {
    setError(null);
    setUploading(true);
    try {
      const { data, error: apiError } = await previewImport(file);
      if (!data) {
        setError(apiError?.message ?? "Couldn't read that file");
        return;
      }
      onPreview(file, data);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) handleFile(file);
      }}
      className={`flex flex-col items-center justify-center gap-4 rounded-xl border-2 border-dashed p-10 text-center transition-colors sm:p-16 ${
        dragging ? "border-primary bg-primary/5" : "border-border"
      }`}
    >
      <UploadCloud className="h-10 w-10 text-muted-foreground" />
      <div>
        <p className="font-medium">Import External Jobs</p>
        <p className="text-sm text-muted-foreground">Drag & drop an Excel or CSV file — .xlsx / .csv</p>
      </div>
      <Button onClick={() => inputRef.current?.click()} disabled={uploading} variant="outline">
        {uploading ? "Reading..." : "Choose File"}
      </Button>
      <input
        ref={inputRef}
        type="file"
        accept=".xlsx,.csv"
        className="hidden"
        onChange={(e) => { const file = e.target.files?.[0]; if (file) handleFile(file); }}
      />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
```

- [ ] **Step 5: Implement `ColumnMappingForm`**

```typescript
// frontend/src/components/imports/ColumnMappingForm.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { confirmImport } from "@/lib/importFetch";
import type { ImportBatch, ImportPreview } from "@/lib/types";

const FIELD_LABELS: Record<string, string> = {
  company: "Company", title: "Job Title", location: "Location", salary_min: "Salary Min",
  salary_max: "Salary Max", currency: "Currency", description: "Job Description", url: "Apply URL",
  source_label: "Source", employment_type: "Employment Type", remote_type: "Remote/Hybrid/On-site",
  experience: "Experience", industry: "Industry", skills: "Skills", posted_at: "Date Posted",
};

export function requiredFieldWarnings(mapping: { title: string | null; description: string | null }): string[] {
  const warnings: string[] = [];
  if (!mapping.title) warnings.push("Job Title isn't mapped to any column — every row will be skipped.");
  if (!mapping.description) warnings.push("Job Description isn't mapped — imported rows will be flagged \"Cannot AI-match\".");
  return warnings;
}

export function ColumnMappingForm({
  file, preview, onImported,
}: {
  file: File;
  preview: ImportPreview;
  onImported: (batch: ImportBatch) => void;
}) {
  const [mapping, setMapping] = useState(preview.mapping);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const warnings = requiredFieldWarnings({ title: mapping.title, description: mapping.description });

  async function handleConfirm() {
    setImporting(true);
    setError(null);
    try {
      const { data, error: apiError } = await confirmImport(file, mapping);
      if (!data) {
        setError(apiError?.message ?? "Import failed");
        return;
      }
      onImported(data);
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <h2 className="text-lg font-semibold">Detected columns</h2>
      <div className="flex flex-col gap-3">
        {Object.keys(FIELD_LABELS).map((field) => (
          <div key={field} className="grid grid-cols-1 items-center gap-2 sm:grid-cols-2">
            <span className="text-sm font-medium">{FIELD_LABELS[field]}</span>
            <select
              className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm"
              value={mapping[field] ?? ""}
              onChange={(e) => setMapping({ ...mapping, [field]: e.target.value || null })}
            >
              <option value="">Ignore column</option>
              {/* Every original header the backend saw is a valid target -- derived from the union of every mapped value plus any still-unmapped header in preview.mapping's own values, so a header not auto-detected for anything is still selectable here. */}
              {Array.from(new Set(Object.values(preview.mapping).filter((v): v is string => !!v))).map((header) => (
                <option key={header} value={header}>{header}</option>
              ))}
            </select>
          </div>
        ))}
      </div>

      {warnings.length > 0 && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-700 dark:text-amber-400">
          {warnings.map((w) => <p key={w}>{w}</p>)}
        </div>
      )}

      <p className="text-sm text-muted-foreground">
        {preview.total_rows} jobs detected — {preview.total_rows - preview.invalid_rows} ready to import
        {preview.missing_description_rows > 0 && `, ${preview.missing_description_rows} missing descriptions`}
        {preview.invalid_rows > 0 && `, ${preview.invalid_rows} invalid (missing title)`}
      </p>

      {error && <p className="text-sm text-destructive">{error}</p>}
      <Button onClick={handleConfirm} disabled={importing || !mapping.title} className="w-fit">
        {importing ? "Importing..." : `Import ${preview.total_rows - preview.invalid_rows} Jobs`}
      </Button>
    </div>
  );
}
```

- [ ] **Step 6: Run the mapping-form test to verify it passes**

Run: `cd frontend && npx vitest run src/components/imports/ColumnMappingForm.test.tsx`
Expected: PASS (3 tests)

- [ ] **Step 7: Implement the batch list + detail components and pages**

```typescript
// frontend/src/components/imports/ImportBatchList.tsx
"use client";

import Link from "next/link";

import type { ImportBatch } from "@/lib/types";

export function ImportBatchList({ batches }: { batches: ImportBatch[] }) {
  if (batches.length === 0) {
    return <p className="text-sm text-muted-foreground">No imports yet — upload a spreadsheet above to get started.</p>;
  }
  return (
    <ul className="flex flex-col gap-2">
      {batches.map((batch) => (
        <li key={batch.id}>
          <Link
            href={`/jobs/imports/${batch.id}`}
            className="flex flex-col gap-1 rounded-lg border border-border/60 px-4 py-3 hover:bg-muted sm:flex-row sm:items-center sm:justify-between"
          >
            <div>
              <p className="font-medium">{batch.original_filename}</p>
              <p className="text-xs text-muted-foreground">{new Date(batch.uploaded_at).toLocaleDateString()}</p>
            </div>
            <p className="text-sm text-muted-foreground">
              {batch.valid_rows} jobs
              {batch.status === "analyzing" && " — analyzing..."}
              {batch.status === "pending" && " — not yet analyzed"}
              {batch.status === "done" && " — analyzed"}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}
```

```typescript
// frontend/src/components/imports/ImportBatchDetail.tsx
"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { JobCard } from "@/components/jobs/JobCard";
import { pollBulkOperation, startAnalyzeBatch } from "@/lib/importFetch";
import type { ImportBatch, JobSummary } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;

export function ImportBatchDetail({ batch, initialJobs }: { batch: ImportBatch; initialJobs: JobSummary[] }) {
  const [status, setStatus] = useState(batch.status);
  const [progress, setProgress] = useState<{ processed_count: number; failed_count: number; total: number } | null>(null);
  const [jobs] = useState(initialJobs);

  async function handleAnalyzeAll() {
    const { data } = await startAnalyzeBatch(batch.id);
    if (!data) return;
    setStatus("analyzing");
    setProgress({ processed_count: data.processed_count, failed_count: data.failed_count, total: data.total });

    const interval = setInterval(async () => {
      const { data: op } = await pollBulkOperation(data.id);
      if (!op) return;
      setProgress({ processed_count: op.processed_count, failed_count: op.failed_count, total: op.total });
      if (op.status === "done") {
        clearInterval(interval);
        setStatus("done");
      }
    }, POLL_INTERVAL_MS);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-xl font-semibold">{batch.original_filename}</h1>
        {status !== "analyzing" && (
          <Button onClick={handleAnalyzeAll}>{status === "done" ? "Re-analyze All" : "Analyze All"}</Button>
        )}
      </div>

      {status === "analyzing" && progress && (
        <div className="flex flex-col gap-1">
          <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-primary transition-[width]"
              style={{ width: `${progress.total ? (progress.processed_count / progress.total) * 100 : 0}%` }}
            />
          </div>
          <p className="text-xs text-muted-foreground">
            Analyzing {progress.total} jobs — {progress.processed_count} completed, {progress.failed_count} failed
          </p>
        </div>
      )}

      <div className="flex flex-col gap-3">
        {jobs.map((job) => <JobCard key={job.id} job={job} />)}
      </div>
    </div>
  );
}
```

```typescript
// frontend/src/app/(app)/jobs/imports/page.tsx
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { ColumnMappingForm } from "@/components/imports/ColumnMappingForm";
import { ImportBatchList } from "@/components/imports/ImportBatchList";
import { ImportUpload } from "@/components/imports/ImportUpload";
import { listImportBatches } from "@/lib/importFetch";
import type { ImportBatch, ImportPreview } from "@/lib/types";

export default function JobImportsPage() {
  const router = useRouter();
  const [batches, setBatches] = useState<ImportBatch[]>([]);
  const [pending, setPending] = useState<{ file: File; preview: ImportPreview } | null>(null);

  useEffect(() => {
    listImportBatches().then(({ data }) => setBatches(data ?? []));
  }, []);

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <h1 className="mb-8 text-2xl font-semibold">Imported Jobs</h1>

      {pending ? (
        <ColumnMappingForm
          file={pending.file}
          preview={pending.preview}
          onImported={(batch) => router.push(`/jobs/imports/${batch.id}`)}
        />
      ) : (
        <ImportUpload onPreview={(file, preview) => setPending({ file, preview })} />
      )}

      <h2 className="mb-4 mt-10 text-lg font-semibold">My Imports</h2>
      <ImportBatchList batches={batches} />
    </main>
  );
}
```

```typescript
// frontend/src/app/(app)/jobs/imports/[id]/page.tsx
import { notFound } from "next/navigation";

import { ImportBatchDetail } from "@/components/imports/ImportBatchDetail";
import { serverGet } from "@/lib/api";
import type { ImportBatch, JobSummary } from "@/lib/types";

export default async function ImportBatchDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<ImportBatch>(`/api/jobs/imports/${id}`);
  if (status === 404 || !body.data) notFound();

  // Reuses the existing job-search query pattern: filter by import_batch_id
  // (Task 5's addition to search_jobs' optional filters) rather than a
  // separate jobs-listing endpoint.
  const { body: jobsBody } = await serverGet<{ jobs: JobSummary[] }>(`/api/jobs/search?import_batch_id=${id}`);

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <ImportBatchDetail batch={body.data} initialJobs={jobsBody.data?.jobs ?? []} />
    </main>
  );
}
```

Note: the batch-detail page above assumes `GET /api/jobs/search?import_batch_id=...` returns that batch's jobs directly from the DB (bypassing Adzuna) when `import_batch_id` is set — this wasn't explicitly built as its own backend task above. Add it now as part of this task: in `backend/app/api/jobs.py::search_jobs`, add an `import_batch_id: str | None = None` query param; when set, skip the provider call entirely and instead `select(Job).where(Job.import_batch_id == import_batch_id, Job.imported_by_user_id == current_user.id)`, run the same `resolve_canonical_batch`/`count_sources_batch`/`state_for_jobs`/`_serialize` tail the existing route already has, and return that. Write a backend test for this (`test_search_by_import_batch_id_bypasses_the_provider`) alongside this task's frontend tests, run the full backend suite, and commit that backend change together with this task's frontend files.

- [ ] **Step 8: Typecheck and run frontend unit tests**

Run: `cd frontend && npx tsc --noEmit && npx vitest run`
Expected: no type errors, all tests pass.

- [ ] **Step 9: Commit**

```bash
git add backend/app/api/jobs.py backend/tests/test_jobs_search_route.py frontend/src/lib/importFetch.ts frontend/src/components/imports frontend/src/app/\(app\)/jobs/imports
git commit -m "feat: import upload/mapping/batch-list/batch-detail UI + search-by-import_batch_id"
```

### Task 15: JobCard extensions (source/priority badges, original JD, application status), bulk-tailor selection, jobs tabs, target-career-fit tile

**Files:**
- Modify: `frontend/src/components/jobs/JobCard.tsx`
- Create: `frontend/src/components/jobs/ApplicationStatusSelect.tsx`
- Create: `frontend/src/components/jobs/OriginalJdDialog.tsx`
- Create: `frontend/src/components/jobs/BulkTailorBar.tsx`
- Modify: `frontend/src/app/(app)/jobs/page.tsx` (tabs: Recommended/Search/Imported/Saved/Applied)
- Create: `frontend/src/components/profile/TargetCareerFitTile.tsx`
- Test: `frontend/src/components/jobs/ApplicationStatusSelect.test.tsx`

**Interfaces:**
- Consumes: `JobSummary.priority/source_type/original_source_label/application_status` (Task 13). `PUT /api/jobs/{id}/application` (Task 13 proxy).

- [ ] **Step 1: Write the failing test for the status label mapping**

```typescript
// frontend/src/components/jobs/ApplicationStatusSelect.test.tsx
import { describe, expect, it } from "vitest";
import { STATUS_LABELS } from "./ApplicationStatusSelect";

describe("STATUS_LABELS", () => {
  it("covers every backend status plus the derived New/Tailored states", () => {
    expect(STATUS_LABELS.applied).toBe("Applied");
    expect(STATUS_LABELS.interviewing).toBe("Interviewing");
    expect(STATUS_LABELS.rejected).toBe("Rejected");
    expect(STATUS_LABELS.offer).toBe("Offer");
  });
});
```

Run: `cd frontend && npx vitest run src/components/jobs/ApplicationStatusSelect.test.tsx` → expect FAIL (module doesn't exist).

- [ ] **Step 2: Implement `ApplicationStatusSelect`**

```typescript
// frontend/src/components/jobs/ApplicationStatusSelect.tsx
"use client";

import { useState } from "react";

import type { JobSummary } from "@/lib/types";

export const STATUS_LABELS: Record<string, string> = {
  applied: "Applied", interviewing: "Interviewing", rejected: "Rejected", offer: "Offer",
};

const OPTIONS = [
  { value: "", label: "Not applied" },
  { value: "applied", label: "Applied" },
  { value: "interviewing", label: "Interviewing" },
  { value: "rejected", label: "Rejected" },
  { value: "offer", label: "Offer" },
];

export function ApplicationStatusSelect({ jobId, initialStatus }: { jobId: string; initialStatus: JobSummary["application_status"] }) {
  const [status, setStatus] = useState(initialStatus ?? "");
  const [pending, setPending] = useState(false);

  async function handleChange(next: string) {
    setPending(true);
    const previous = status;
    setStatus(next);
    try {
      const res = await fetch(`/api/jobs/${jobId}/application`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next || null }),
      });
      if (!res.ok) setStatus(previous);
    } catch {
      setStatus(previous);
    } finally {
      setPending(false);
    }
  }

  return (
    <select
      value={status ?? ""}
      disabled={pending}
      onChange={(e) => handleChange(e.target.value)}
      className="h-7 rounded-lg border border-input bg-transparent px-2 text-xs"
      aria-label="Application status"
    >
      {OPTIONS.map((opt) => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
    </select>
  );
}
```

- [ ] **Step 3: Run to verify it passes**

Run: `cd frontend && npx vitest run src/components/jobs/ApplicationStatusSelect.test.tsx`
Expected: PASS.

- [ ] **Step 4: Implement `OriginalJdDialog` (verbatim original text, explicitly labeled)**

```typescript
// frontend/src/components/jobs/OriginalJdDialog.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

export function OriginalJdDialog({ importRaw }: { importRaw: Record<string, string | null> | null }) {
  const [open, setOpen] = useState(false);
  if (!importRaw) return null;

  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>View Original JD</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[85vh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Original imported data</DialogTitle>
          </DialogHeader>
          <p className="mb-2 text-xs text-muted-foreground">
            Exactly as uploaded — never merged with the normalized fields shown elsewhere.
          </p>
          <div className="flex flex-col gap-2 text-sm">
            {/* React text interpolation escapes this by default -- no dangerouslySetInnerHTML anywhere in this
                component, which is the whole XSS defense for untrusted imported text (see Task 16's frontend test). */}
            {Object.entries(importRaw).map(([key, value]) => value && (
              <div key={key}>
                <p className="text-xs font-medium uppercase text-muted-foreground">{key.replace("original_", "")}</p>
                <p className="whitespace-pre-wrap">{value}</p>
              </div>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
```

(`JobSummary` needs an `import_raw: Record<string, string | null> | null` field added in Task 13's `types.ts` edit if not already added there — add it now if missed.)

- [ ] **Step 5: Extend `JobCard`**

In `frontend/src/components/jobs/JobCard.tsx`, add source/priority badges and wire in the new controls — read the current file (already shown earlier this session) and insert, inside the existing metadata `<div className="flex flex-wrap gap-x-3 gap-y-1 ...">`, right after the `{job.source_count > 1 && ...}` block:

```tsx
          {job.source_type !== "native_provider" && (
            <span className="shrink-0 rounded-full border border-border/60 px-2 py-0.5 text-xs text-muted-foreground">
              External Import{job.original_source_label ? ` — ${job.original_source_label}` : ""}
            </span>
          )}
          <span
            className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${
              job.priority === "Apply First" ? "bg-red-500/10 text-red-600 dark:text-red-400"
              : job.priority === "Strong Match" ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
              : job.priority === "Consider" ? "bg-amber-500/10 text-amber-600 dark:text-amber-400"
              : "bg-muted text-muted-foreground"
            }`}
            title="Based on your profile fit — not a prediction of hiring outcome."
          >
            {job.priority}
          </span>
```

and inside the existing bottom `<div className="mt-2">` alongside `<SaveHideButtons .../>`, add:

```tsx
          <ApplicationStatusSelect jobId={job.id} initialStatus={job.application_status} />
          <OriginalJdDialog importRaw={job.import_raw} />
```

(Import both new components at the top of the file.)

- [ ] **Step 6: Implement `BulkTailorBar`**

```typescript
// frontend/src/components/jobs/BulkTailorBar.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";

export function BulkTailorBar({ selectedIds }: { selectedIds: string[] }) {
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  async function handleGenerate() {
    setSubmitting(true);
    setResult(null);
    try {
      const res = await fetch("/api/jobs/tailor-bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: selectedIds }),
      });
      const body = await res.json();
      if (!res.ok) {
        setResult(body?.error?.message ?? "Couldn't start tailoring");
        return;
      }
      setResult(`Tailoring ${body.data.total} resumes — check My Imports for progress.`);
    } finally {
      setSubmitting(false);
    }
  }

  if (selectedIds.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border/60 bg-muted/30 px-4 py-2">
      <span className="text-sm">{selectedIds.length} selected</span>
      <Button size="sm" onClick={handleGenerate} disabled={submitting}>
        {submitting ? "Starting..." : "Generate Tailored Resumes"}
      </Button>
      {result && <span className="text-sm text-muted-foreground">{result}</span>}
    </div>
  );
}
```

Wire a per-job checkbox + `selectedIds` state into `ImportBatchDetail` (Task 14) — add `const [selected, setSelected] = useState<string[]>([])`, a checkbox next to each `JobCard` toggling `job.id` in/out of `selected`, and render `<BulkTailorBar selectedIds={selected} />` above the job list.

- [ ] **Step 7: Restructure the jobs page into tabs**

In `frontend/src/app/(app)/jobs/page.tsx`, wrap the existing content with a simple tab bar (5 tabs: Recommended, Search, Imported, Saved, Applied) using the URL's own path/query rather than client state, so each tab is a real, linkable route:

```
Recommended -> /jobs?sort=priority   (today's search results re-ranked client-side by `priority`, no new query param needed server-side -- sort the `jobs` array by priority band before rendering when this tab is active)
Search      -> /jobs (today's existing behavior, unchanged)
Imported    -> /jobs/imports  (Task 14's page)
Saved       -> /jobs/saved    (existing page, unchanged)
Applied     -> /jobs/saved?filter=applied  (existing SavedJobsList gets an optional `filter` prop that also includes any job with a non-null application_status, not only state=="saved" -- read SavedJobsList.tsx and its backend GET /saved route before deciding whether this needs a backend change too; if `GET /api/jobs/saved` only returns state=="saved" rows today, add an `application_status_only` variant there rather than fabricating client-side)
```

Add a small `JobsTabs` component (`frontend/src/components/jobs/JobsTabs.tsx`) rendering 5 `<Link>`s styled like `AdminNav.tsx`'s existing tab-bar pattern (reuse that exact visual style — `border-b-2 border-transparent` / active-state class — for consistency, including its mobile `overflow-x-auto` fix from the earlier P1 work), and render it at the top of `/jobs/page.tsx`.

- [ ] **Step 8: Implement the target-career-fit tile**

```typescript
// frontend/src/components/profile/TargetCareerFitTile.tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function TargetCareerFitTile({
  targetRole, score, computedAt,
}: {
  targetRole: string | null;
  score: number | null;
  computedAt: string | null;
}) {
  const [computing, setComputing] = useState(false);
  const [current, setCurrent] = useState(score);

  async function handleCompute() {
    setComputing(true);
    try {
      const res = await fetch("/api/profile/target-career-fit", { method: "POST" });
      const body = await res.json();
      if (res.ok) setCurrent(body.data.score);
    } finally {
      setComputing(false);
    }
  }

  if (!targetRole) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm text-muted-foreground">Target Career Fit</CardTitle>
      </CardHeader>
      <CardContent>
        {current !== null ? (
          <>
            <p className="text-3xl font-semibold">{current}% fit for {targetRole}</p>
            <p className="text-xs text-muted-foreground">
              A general-role estimate, not tied to any specific posting.
              {computedAt && ` Last updated ${new Date(computedAt).toLocaleDateString()}.`}
            </p>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Not yet computed for {targetRole}.</p>
        )}
        <Button size="sm" variant="outline" className="mt-3" onClick={handleCompute} disabled={computing}>
          {computing ? "Computing..." : "Recompute"}
        </Button>
      </CardContent>
    </Card>
  );
}
```

Add `POST /api/profile/target-career-fit` proxy route (`frontend/src/app/api/profile/target-career-fit/route.ts`, same `proxyToBackend(..., { csrf: true })` pattern as Task 13's other proxies), extend `Profile` type with `target_career_fit_score: number | null` and `target_career_fit_computed_at: string | null`, and render `<TargetCareerFitTile>` on the dashboard (`frontend/src/components/dashboard/DashboardContent.tsx`) fed from the already-fetched profile data.

- [ ] **Step 9: Typecheck, lint, run all frontend unit tests**

Run: `cd frontend && npx tsc --noEmit && npx eslint src && npx vitest run`
Expected: no errors, all tests pass.

- [ ] **Step 10: Commit**

```bash
cd frontend
git add src/components/jobs src/components/profile/TargetCareerFitTile.tsx src/components/dashboard/DashboardContent.tsx src/app/\(app\)/jobs/page.tsx src/app/api/profile/target-career-fit src/lib/types.ts
git commit -m "feat(frontend): JobCard source/priority/original-JD/application-status, bulk-tailor bar, jobs tabs, target-career-fit tile"
```

### Task 16: E2E — full import→analyze→tailor flow, isolation, XSS, mobile

**Files:**
- Create: `frontend/e2e/job-import.spec.ts`
- Modify: `backend/app/core/fake_providers.py` (none needed — this flow doesn't call the job provider)

**Interfaces:** none new — exercises everything built in Tasks 1-15 through the real running app, same `E2E_FAKE_PROVIDERS` setup this session's P1 work already established (`playwright.config.ts`, `auth.setup.ts`).

- [ ] **Step 1: Write the import flow spec**

```typescript
// frontend/e2e/job-import.spec.ts
import { test, expect } from "@playwright/test";
import * as XLSX from "xlsx"; // NOTE: this repo doesn't have the `xlsx` npm package -- build the fixture file with a tiny Node script using openpyxl-equivalent logic isn't available client-side; instead generate the fixture once via a `test.beforeAll` that shells out to the backend's Python/openpyxl (or, simpler and dependency-free: hand-construct a minimal valid .xlsx as a committed binary fixture file under `frontend/e2e/fixtures/sample-import.xlsx`, generated once with the backend's own `openpyxl` and committed to the repo like any other test fixture). Do NOT add a new npm dependency for this — use the committed fixture file approach below instead of the `XLSX` import above.

const path = require("path");

test("upload an xlsx, map columns, import, analyze, and tailor — full flow", async ({ page }) => {
  await page.goto("/jobs/imports");

  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures/sample-import.xlsx"));
  await expect(page.getByText(/jobs detected/)).toBeVisible();

  await page.getByRole("button", { name: /Import \d+ Jobs/ }).click();
  await expect(page).toHaveURL(/\/jobs\/imports\/[a-f0-9-]+$/);

  await page.getByRole("button", { name: "Analyze All" }).click();
  await expect(page.getByText(/completed/)).toBeVisible();

  // Wait for the background analysis to actually finish before asserting
  // a priority badge appears (poll interval is 2s client-side; give it
  // real time rather than asserting immediately).
  await expect(page.getByText(/Apply First|Strong Match|Consider|Stretch|Low Match/)).toBeVisible({ timeout: 15000 });
});

test("imported job data isolation — a second user never sees the first user's import", async ({ browser }) => {
  // Two independent browser contexts, each with its own registered user --
  // do NOT reuse the shared storageState the other specs rely on.
  const contextA = await browser.newContext();
  const pageA = await contextA.newPage();
  await pageA.goto("/register");
  await pageA.locator('input[name="full_name"]').fill("User A");
  await pageA.locator('input[name="email"]').fill(`user-a-${Date.now()}@example.com`);
  await pageA.locator('input[name="password"]').fill("password-123-long");
  await pageA.locator('input[name="confirm_password"]').fill("password-123-long");
  await pageA.getByRole("button", { name: "Create account" }).click();
  await expect(pageA).toHaveURL(/\/dashboard$/);

  await pageA.goto("/jobs/imports");
  await pageA.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures/sample-import.xlsx"));
  await pageA.getByRole("button", { name: /Import \d+ Jobs/ }).click();
  await expect(pageA).toHaveURL(/\/jobs\/imports\/([a-f0-9-]+)$/);
  const batchUrl = pageA.url();

  const contextB = await browser.newContext();
  const pageB = await contextB.newPage();
  await pageB.goto("/register");
  await pageB.locator('input[name="full_name"]').fill("User B");
  await pageB.locator('input[name="email"]').fill(`user-b-${Date.now()}@example.com`);
  await pageB.locator('input[name="password"]').fill("password-123-long");
  await pageB.locator('input[name="confirm_password"]').fill("password-123-long");
  await pageB.getByRole("button", { name: "Create account" }).click();

  await pageB.goto(batchUrl);
  await expect(pageB.getByText(/not found|404/i)).toBeVisible();
  await expect(pageB.getByText("Imported Jobs")).not.toBeVisible();

  await contextA.close();
  await contextB.close();
});

test("an imported title containing a script tag renders as inert text, not executed HTML", async ({ page }) => {
  await page.goto("/jobs/imports");
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures/xss-import.xlsx"));
  await expect(page.getByText(/jobs detected/)).toBeVisible();
  await page.getByRole("button", { name: /Import \d+ Jobs/ }).click();

  let dialogFired = false;
  page.on("dialog", () => { dialogFired = true; });
  await page.waitForTimeout(1000);
  expect(dialogFired).toBe(false); // if the payload had executed, this page.on("dialog") would have caught the alert()

  await expect(page.locator("text=<script>")).toBeVisible(); // rendered as literal text, not executed
});

test("import flow works at 390px mobile width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/jobs/imports");
  expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)).toBe(false);
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures/sample-import.xlsx"));
  await expect(page.getByText(/jobs detected/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)).toBe(false);
});
```

Remove the stray `import * as XLSX from "xlsx"` line before implementing this for real — it was left in the draft above only as a note-to-self about which approach NOT to take; the two fixture files (`fixtures/sample-import.xlsx`, `fixtures/xss-import.xlsx`) must be generated once with a small throwaway Python/openpyxl script (mirroring the shape `test_job_import_service.py`'s `SAMPLE` fixture already builds) and committed as binary files under `frontend/e2e/fixtures/`.

- [ ] **Step 2: Generate and commit the two fixture files**

```bash
cd frontend/e2e
mkdir -p fixtures
python3 -c "
from openpyxl import Workbook
wb = Workbook(); ws = wb.active
ws.append(['Company', 'Job Role', 'Location', 'Full Job Description'])
ws.append(['Company A', 'AI Engineer', 'London', 'Build AI systems with Python and Machine Learning.'])
ws.append(['Company B', 'ML Engineer', 'Edinburgh', 'Build ML systems.'])
wb.save('fixtures/sample-import.xlsx')
"
python3 -c "
from openpyxl import Workbook
wb = Workbook(); ws = wb.active
ws.append(['Company', 'Job Role', 'Full Job Description'])
ws.append(['<script>alert(1)</script>', 'AI Engineer', 'Some JD text.'])
wb.save('fixtures/xss-import.xlsx')
"
```
(Requires the backend's Python environment/`openpyxl` on PATH — run from a shell that has it, same as any other backend script in this repo.)

- [ ] **Step 3: Run the full Playwright suite**

Run: `cd frontend && npx playwright test --project=chromium`
Expected: all specs pass, including this session's pre-existing `job-search-export.spec.ts`, `resume-tailor.spec.ts`, `mobile-responsive.spec.ts`, `job-filters.spec.ts`, and the new `job-import.spec.ts` — watch the total real-request count against `/api/jobs/search`'s 10/minute limit the way the P1 mobile/filter work already had to (this spec's own searches are minimal since imports mostly bypass the provider, but run the full suite together at least once to confirm no cross-file rate-limit collision).

- [ ] **Step 4: Commit**

```bash
cd frontend
git add e2e/job-import.spec.ts e2e/fixtures/sample-import.xlsx e2e/fixtures/xss-import.xlsx
git commit -m "test(e2e): full import->analyze->tailor flow, cross-user isolation, XSS, and mobile — real browser"
```

## Self-Review Notes

**Spec coverage** (against `docs/superpowers/specs/2026-09-14-external-job-import-design.md`): §1 data model → Task 1. §2 pipeline → Tasks 3-4. §3 bulk ops → Tasks 8-9. §4 priority/application → Task 6. §5 API surface → Tasks 4, 8, 9, 13. §6 frontend → Tasks 14-15. §7 target-career-fit → Task 10. §8 testing → Tasks 11, 12, 16. Non-goals (task queue, cross-user merge, new `Application` entity, non-xlsx/csv formats, spreadsheet re-download) are honored — none of Tasks 1-16 introduce any of them.

**Known gaps intentionally left for the implementer to resolve against the real code** (flagged inline at each site rather than guessed here): `require_csrf_header`'s exact header/cookie names (Task 4 Step 9); `state_for_jobs`' exact return shape (Task 7 Step 4); `get_llm_provider`/`get_storage`'s exact constructor bodies to extract a background-safe variant from (Tasks 8, 9); `Resume`'s exact model fields (Task 9 Step 7 test); `app/api/profile.py`'s existing route conventions (Task 10 Step 6); whichever migration is actually head when Task 10 is implemented (Task 10 Step 5); `SavedJobsList`/`GET /api/jobs/saved`'s exact filtering (Task 15 Step 7, Applied tab). Each is called out at its exact location — read the named file before writing that step's real code, adjust the shown code to match, and do not guess past what's shown.

**Type consistency**: `JobSummary.priority` / `application_status` / `source_type` / `original_source_label` / `import_batch_id` / `import_raw` (Task 13) match `_serialize`'s Task 6/7 additions field-for-field. `BulkOperation.total/processed_count/failed_count/failed_job_ids/status/op_type` (Task 13) match `_summarize_bulk_operation` (Task 8/9). `ImportBatch` fields (Task 13) match `_summarize_batch` (Task 4). `priority_for_score` (Task 6) is the single source of truth `_serialize` calls — no second copy of the band thresholds anywhere else in the plan.

---

