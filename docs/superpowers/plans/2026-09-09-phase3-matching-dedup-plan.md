# Phase 3, Spec 3: Matching + Dedup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the gaps Phase 3 Spec 1 deferred on `Job` (experience level, empty `requirements`/`skills`), add cross-source dedup on top of Spec 2's `(source, external_id)` upsert key, and add AI-powered job/resume match scoring — all backend-only, same slice pattern as Specs 1 and 2.

**Architecture:** Three new `app/core/*` modules (`experience_level.py`, `job_dedup.py`, `job_matching.py`), each independently testable with no FastAPI imports. `experience_level` and dedup are computed eagerly inside `upsert_jobs` on every upsert (cheap, deterministic, no LLM). Match scoring's LLM analysis is cached on `Job` the same way `JobDescription.analysis` already works — computed lazily on first `GET /{job_id}/match`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0 (`Mapped`/`mapped_column`), Alembic, pytest, slowapi rate limiting. Matches the existing `backend/` stack — no new dependencies.

## Global Constraints

- Backend-only slice — no frontend work in this spec (that's Spec 4).
- `compute_match` (`app/core/matching.py`) is reused unchanged — its 7 categories, `requirements` shape, and scoring logic are not modified.
- `NormalizedJob` (`app/schemas/job.py`) gets no new fields — `experience_level` and dedup are derived from existing `title`/`description`/`company`/`location`, not carried on the schema.
- Dedup's "first-seen-with-that-triple wins canonical status" is permanent — never recomputed or re-evaluated later.
- No cross-currency salary conversion — a currency mismatch is treated as "can't evaluate" (100, not penalized).
- Any route that can trigger an LLM call is rate-limited `10/minute` via `app.core.rate_limit.limiter`, matching `analyze`/`tailor`.
- GET routes carry no CSRF dependency, matching every other GET route in the codebase.
- Run tests from `backend/`: `pytest tests/path/test.py -v`.

---

### Task 1: `experience_level` heuristic

**Files:**
- Create: `backend/app/core/experience_level.py`
- Test: `backend/tests/test_experience_level.py`

**Interfaces:**
- Consumes: nothing (pure function, no other Spec 3 module).
- Produces: `experience_level(title: str, description: str) -> str | None` — Task 4 (`job_upsert.py`) calls this on every upsert.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_experience_level.py
from app.core.experience_level import experience_level


def test_principal_in_title():
    assert experience_level("Principal Engineer", "") == "principal"


def test_lead_in_title():
    assert experience_level("Lead Data Scientist", "") == "lead"


def test_staff_counts_as_lead():
    assert experience_level("Staff Software Engineer", "") == "lead"


def test_senior_in_title():
    assert experience_level("Senior Backend Engineer", "") == "senior"


def test_sr_abbreviation_counts_as_senior():
    assert experience_level("Sr. Data Engineer", "") == "senior"


def test_graduate_counts_as_entry():
    assert experience_level("Graduate Software Engineer", "") == "entry"


def test_junior_counts_as_entry():
    assert experience_level("Junior Developer", "") == "entry"


def test_intern_counts_as_entry():
    assert experience_level("Summer Internship", "") == "entry"


def test_entry_level_hyphenated_counts_as_entry():
    assert experience_level("Entry-Level Analyst", "") == "entry"


def test_specificity_principal_beats_senior_in_same_title():
    assert experience_level("Principal Senior Engineer", "") == "principal"


def test_no_keyword_anywhere_returns_none():
    assert experience_level("Software Engineer", "Build things with Python.") is None


def test_falls_back_to_description_when_title_has_no_signal():
    assert experience_level("Software Engineer", "5+ years senior experience required.") == "senior"


def test_title_signal_wins_over_conflicting_description_signal():
    assert experience_level("Senior Engineer", "This is a junior-friendly team.") == "senior"


def test_mid_is_never_inferred():
    # "mid" is a valid stored value elsewhere but this heuristic never outputs it
    assert experience_level("Mid-Level Engineer", "") is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_experience_level.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.experience_level'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/core/experience_level.py
import re

# Checked in specificity order: a title mentioning multiple keywords
# resolves to the most specific one, not whichever pattern happens to run
# first ("Principal Senior Engineer" -> "principal", not "senior").
_LEVEL_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("principal", re.compile(r"\bprincipal\b", re.IGNORECASE)),
    ("lead", re.compile(r"\blead\b|\bstaff\b", re.IGNORECASE)),
    ("senior", re.compile(r"\bsenior\b|\bsr\.?\b", re.IGNORECASE)),
    (
        "entry",
        re.compile(r"\bentry.level\b|\bgraduate\b|\bjunior\b|\bjr\.?\b|\bintern(ship)?\b", re.IGNORECASE),
    ),
]


def experience_level(title: str, description: str) -> str | None:
    """Best-effort keyword scan — not authoritative, mirrors
    job_provider.py's `_remote_type` heuristic. Checks `title` first (most
    reliable signal) in specificity order; only falls back to scanning
    `description` if nothing in the title matched. "mid" is a valid stored
    value elsewhere (a future signal source, or manual data) but this
    heuristic never infers it — there's no reliable "mid-level" keyword the
    way there is for the other five. Returns None rather than guessing when
    nothing matches."""
    for text in (title, description):
        for level, pattern in _LEVEL_PATTERNS:
            if pattern.search(text):
                return level
    return None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_experience_level.py -v`
Expected: PASS (14 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/experience_level.py backend/tests/test_experience_level.py
git commit -m "feat(backend): experience_level keyword heuristic"
```

---

### Task 2: `Job` model additions (migration 0007)

**Files:**
- Modify: `backend/app/models/job.py`
- Create: `backend/migrations/versions/0007_job_matching_dedup.py`
- Modify: `backend/tests/test_job_model.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `Job.experience_level: str | None`, `Job.duplicate_of_job_id: str | None`, `Job.analysis: dict | None`, `Job.analyzed_at: datetime | None` — Task 4 sets `experience_level`/`duplicate_of_job_id`, Task 6 sets/reads `analysis`/`analyzed_at`, Task 3/7 read `duplicate_of_job_id`.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_job_model.py` (existing file — add these functions after the last one):

```python
def test_new_fields_default_to_none():
    job = _job()
    assert job.experience_level is None
    assert job.duplicate_of_job_id is None
    assert job.analysis is None
    assert job.analyzed_at is None


def test_experience_level_and_analysis_can_be_set(db_session):
    job = _job()
    job.experience_level = "senior"
    job.analysis = {"required_skills": ["Python"]}
    from app.core.timeutil import utcnow

    job.analyzed_at = utcnow()
    db_session.add(job)
    db_session.commit()

    fetched = db_session.get(Job, job.id)
    assert fetched.experience_level == "senior"
    assert fetched.analysis == {"required_skills": ["Python"]}
    assert fetched.analyzed_at is not None


def test_duplicate_of_job_id_points_at_another_job(db_session):
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()

    duplicate = _job(source="indeed", external_id="1")
    duplicate.duplicate_of_job_id = canonical.id
    db_session.add(duplicate)
    db_session.commit()

    fetched = db_session.get(Job, duplicate.id)
    assert fetched.duplicate_of_job_id == canonical.id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_model.py -v`
Expected: FAIL with `AttributeError: 'Job' object has no attribute 'experience_level'`

- [ ] **Step 3: Add the columns to the model**

In `backend/app/models/job.py`, change the import line and add four columns after `remote_type`:

```python
from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
```

```python
    remote_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    experience_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    duplicate_of_job_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=True)
    analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

- [ ] **Step 4: Write the migration**

```python
# backend/migrations/versions/0007_job_matching_dedup.py
"""add job matching + dedup fields

Revision ID: c6925c2f96c4
Revises: a3f8c91e5b2d
Create Date: 2026-09-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c6925c2f96c4'
down_revision: Union[str, None] = 'a3f8c91e5b2d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('experience_level', sa.String(length=20), nullable=True))
    op.add_column('jobs', sa.Column('duplicate_of_job_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('analysis', sa.JSON(), nullable=True))
    op.add_column('jobs', sa.Column('analyzed_at', sa.DateTime(), nullable=True))
    op.create_foreign_key(
        'fk_jobs_duplicate_of_job_id', 'jobs', 'jobs', ['duplicate_of_job_id'], ['id']
    )


def downgrade() -> None:
    op.drop_constraint('fk_jobs_duplicate_of_job_id', 'jobs', type_='foreignkey')
    op.drop_column('jobs', 'analyzed_at')
    op.drop_column('jobs', 'analysis')
    op.drop_column('jobs', 'duplicate_of_job_id')
    op.drop_column('jobs', 'experience_level')
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_job_model.py -v`
Expected: PASS (all tests, including the 3 new ones)

- [ ] **Step 6: Commit**

```bash
git add backend/app/models/job.py backend/migrations/versions/0007_job_matching_dedup.py backend/tests/test_job_model.py
git commit -m "feat(backend): Job model fields for matching + dedup + migration 0007"
```

---

### Task 3: `app/core/job_dedup.py`

**Files:**
- Create: `backend/app/core/job_dedup.py`
- Test: `backend/tests/test_job_dedup.py`

**Interfaces:**
- Consumes: `Job` (Task 2).
- Produces: `find_canonical_match(db, title, company, location) -> Job | None`, `resolve_canonical(db, job) -> Job`, `count_sources(db, canonical_job_id) -> int` — Task 4 calls `find_canonical_match`, Task 7 calls `resolve_canonical` and `count_sources`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_dedup.py
from app.core.job_dedup import count_sources, find_canonical_match, resolve_canonical
from app.models.job import Job


def _job(source, external_id, title="Engineer", company="Acme", location="London", duplicate_of_job_id=None):
    return Job(
        source=source, external_id=external_id, title=title, company=company, location=location,
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{source}/{external_id}",
        duplicate_of_job_id=duplicate_of_job_id,
    )


def test_normalize_ignores_case_and_extra_whitespace(db_session):
    canonical = _job("adzuna", "1", title="Senior  Engineer", company="Acme  Ltd", location="  London ")
    db_session.add(canonical)
    db_session.commit()

    match = find_canonical_match(db_session, "senior engineer", "acme ltd", "london")
    assert match.id == canonical.id


def test_no_match_when_triple_differs(db_session):
    db_session.add(_job("adzuna", "1", title="Senior Engineer", company="Acme", location="London"))
    db_session.commit()

    assert find_canonical_match(db_session, "Senior Engineer", "Acme", "Manchester") is None


def test_ignores_non_canonical_rows(db_session):
    canonical = _job("adzuna", "1", title="Engineer", company="Acme", location="London")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job("indeed", "1", title="Engineer", company="Acme", location="London", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    # A third source with the same triple must match the canonical, not the duplicate
    match = find_canonical_match(db_session, "Engineer", "Acme", "London")
    assert match.id == canonical.id


def test_resolve_canonical_returns_self_when_canonical(db_session):
    job = _job("adzuna", "1")
    db_session.add(job)
    db_session.commit()

    assert resolve_canonical(db_session, job).id == job.id


def test_resolve_canonical_follows_duplicate_pointer(db_session):
    canonical = _job("adzuna", "1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job("indeed", "1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    assert resolve_canonical(db_session, duplicate).id == canonical.id


def test_count_sources_includes_canonical_and_all_duplicates(db_session):
    canonical = _job("adzuna", "1")
    db_session.add(canonical)
    db_session.commit()
    db_session.add(_job("indeed", "1", duplicate_of_job_id=canonical.id))
    db_session.add(_job("reed", "1", duplicate_of_job_id=canonical.id))
    db_session.commit()

    assert count_sources(db_session, canonical.id) == 3


def test_count_sources_is_one_for_a_job_with_no_duplicates(db_session):
    job = _job("adzuna", "1")
    db_session.add(job)
    db_session.commit()

    assert count_sources(db_session, job.id) == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_dedup.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.job_dedup'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/core/job_dedup.py
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.job import Job


def _normalize(s: str) -> str:
    return " ".join(s.split()).strip().lower()


def find_canonical_match(db: Session, title: str, company: str, location: str) -> Job | None:
    """Linear scan over canonical jobs (duplicate_of_job_id IS NULL),
    comparing normalized (title, company, location) triples in Python —
    whitespace collapsing isn't expressible as a portable SQL filter, and a
    plain scan is acceptable at this app's scale (job_upsert.py takes the
    same simple-over-optimized stance elsewhere). Only called on the insert
    path of upsert_jobs; a fuzzier or indexed approach is explicitly future
    work per the Spec 3 design doc."""
    target = (_normalize(title), _normalize(company), _normalize(location))
    canonicals = db.scalars(select(Job).where(Job.duplicate_of_job_id.is_(None))).all()
    for candidate in canonicals:
        candidate_triple = (_normalize(candidate.title), _normalize(candidate.company), _normalize(candidate.location))
        if candidate_triple == target:
            return candidate
    return None


def resolve_canonical(db: Session, job: Job) -> Job:
    """Returns `job` itself if it's already canonical, else the Job its
    duplicate_of_job_id points to. Falls back to `job` itself if the
    pointed-to row is somehow gone, rather than raising."""
    if job.duplicate_of_job_id is None:
        return job
    canonical = db.get(Job, job.duplicate_of_job_id)
    return canonical if canonical is not None else job


def count_sources(db: Session, canonical_job_id: str) -> int:
    """How many Job rows (the canonical row itself, plus every row whose
    duplicate_of_job_id points at it) share this canonical id."""
    return (
        db.scalar(
            select(func.count())
            .select_from(Job)
            .where(or_(Job.id == canonical_job_id, Job.duplicate_of_job_id == canonical_job_id))
        )
        or 0
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_dedup.py -v`
Expected: PASS (7 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/job_dedup.py backend/tests/test_job_dedup.py
git commit -m "feat(backend): job_dedup — canonical-match lookup, resolve, source count"
```

---

### Task 4: Wire `experience_level` + dedup into `upsert_jobs`

**Files:**
- Modify: `backend/app/core/job_upsert.py`
- Modify: `backend/tests/test_job_upsert.py`

**Interfaces:**
- Consumes: `experience_level` (Task 1), `find_canonical_match` (Task 3).
- Produces: `upsert_jobs` now also sets `Job.experience_level` on every upsert and `Job.duplicate_of_job_id` on insert — no signature change, so Spec 2's `GET /api/jobs/search` route (`app/api/jobs.py`) keeps working unmodified until Task 7 extends it.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_job_upsert.py`:

```python
def test_upsert_sets_experience_level_from_title(db_session):
    job = upsert_jobs(db_session, [_normalized(title="Senior Engineer")])[0]
    assert job.experience_level == "senior"


def test_upsert_recomputes_experience_level_on_update(db_session):
    first = upsert_jobs(db_session, [_normalized(title="Engineer")])[0]
    assert first.experience_level is None

    updated = upsert_jobs(db_session, [_normalized(title="Senior Engineer")])[0]
    assert updated.experience_level == "senior"


def test_upsert_sets_duplicate_of_job_id_when_a_matching_canonical_exists(db_session):
    first = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/1",
        )
    ])[0]
    assert first.duplicate_of_job_id is None  # first-seen is canonical

    second = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert second.duplicate_of_job_id == first.id


def test_upsert_leaves_duplicate_of_job_id_unset_when_no_match_exists(db_session):
    job = upsert_jobs(db_session, [_normalized()])[0]
    assert job.duplicate_of_job_id is None


def test_upsert_never_touches_duplicate_of_job_id_on_update(db_session):
    from app.models.job import Job

    canonical = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="adzuna", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/1",
        )
    ])[0]
    duplicate = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert duplicate.duplicate_of_job_id == canonical.id

    # Re-upserting the duplicate (an update, not a new insert) must not
    # re-evaluate or clear its canonical pointer.
    updated_duplicate = upsert_jobs(db_session, [
        NormalizedJob(
            external_id="1", source="indeed", title="Engineer (Updated)", company="Acme",
            location="London", description="Build things.", url="https://example.com/2",
        )
    ])[0]
    assert updated_duplicate.id == duplicate.id
    assert updated_duplicate.duplicate_of_job_id == canonical.id
    assert db_session.query(Job).count() == 2
```

Add `NormalizedJob` to the existing import line at the top of the file:

```python
from app.core.job_upsert import upsert_jobs
from app.core.timeutil import utcnow
from app.models.job import Job
from app.schemas.job import NormalizedJob
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_upsert.py -v`
Expected: FAIL — `experience_level`/`duplicate_of_job_id` assertions fail (both None regardless of input)

- [ ] **Step 3: Write the implementation**

In `backend/app/core/job_upsert.py`, add two imports and update `_apply_fields` and `_upsert_one`:

```python
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.experience_level import experience_level
from app.core.job_dedup import find_canonical_match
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
    job.experience_level = experience_level(normalized.title, normalized.description)
```

```python
def _find_existing(db: Session, normalized: NormalizedJob) -> Job | None:
    return db.scalar(
        select(Job).where(Job.source == normalized.source, Job.external_id == normalized.external_id)
    )


def _upsert_one(db: Session, normalized: NormalizedJob, now: datetime) -> Job:
    existing = _find_existing(db, normalized)
    if existing is not None:
        _apply_fields(existing, normalized)
        existing.last_seen_at = now
        return existing

    # The jobs table is global/shared, so a concurrent request can insert
    # the same (source, external_id) between our SELECT above and this
    # INSERT. A SAVEPOINT lets just this insert fail and roll back without
    # poisoning the whole batch's outer transaction; on a race loss, fall
    # through to updating the row the other request created.
    #
    # Dedup is evaluated only here, on the genuine-insert path — a row
    # reached via _find_existing above is an update, not a new dedup
    # candidate, and duplicate_of_job_id is never touched on that path.
    try:
        with db.begin_nested():
            canonical = find_canonical_match(db, normalized.title, normalized.company, normalized.location)
            job = Job(
                source=normalized.source, external_id=normalized.external_id,
                first_seen_at=now, last_seen_at=now,
                duplicate_of_job_id=canonical.id if canonical is not None else None,
            )
            _apply_fields(job, normalized)
            db.add(job)
            db.flush()
        return job
    except IntegrityError:
        existing = _find_existing(db, normalized)
        if existing is None:
            raise  # some other integrity error - don't swallow it
        _apply_fields(existing, normalized)
        existing.last_seen_at = now
        return existing
```

(`upsert_jobs` itself is unchanged.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_upsert.py -v`
Expected: PASS (all tests, including the 5 new ones)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/job_upsert.py backend/tests/test_job_upsert.py
git commit -m "feat(backend): wire experience_level + dedup into upsert_jobs"
```

---

### Task 5: `app/core/job_matching.py`

**Files:**
- Create: `backend/app/core/job_matching.py`
- Test: `backend/tests/test_job_matching.py`

**Interfaces:**
- Consumes: `compute_match` (`app/core/matching.py`, unchanged), `Job` (Task 2).
- Produces: `JOB_MATCH_WEIGHTS: dict[str, float]`, `compute_job_match(resume_profile: dict, user_profile: dict, job: Job, jd_analysis: dict) -> dict` — Task 6's route calls `compute_job_match` directly.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_matching.py
from app.core.job_matching import JOB_MATCH_WEIGHTS, _score_location, _score_salary, compute_job_match
from app.models.job import Job


ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}

RESUME_PROFILE = {
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "projects": [], "certifications": [], "achievements": [],
}


def _job(remote_type="on_site", location="London", salary_max=None, currency=None):
    return Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location=location,
        description="Build things.", requirements=[], skills=[], url="https://example.com/1",
        remote_type=remote_type, salary_max=salary_max, currency=currency,
    )


# --- location scoring ---

def test_location_scores_100_when_no_preference_set_at_all():
    job = _job()
    assert _score_location(job, {"remote_preference": None, "preferred_cities": [], "preferred_countries": []}) == 100.0


def test_location_scores_100_for_remote_job_when_user_accepts_remote():
    job = _job(remote_type="remote")
    profile = {"remote_preference": "remote", "preferred_cities": [], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


def test_location_scores_100_on_city_substring_match():
    job = _job(remote_type="on_site", location="Central London")
    profile = {"remote_preference": None, "preferred_cities": ["london"], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


def test_location_scores_100_on_country_substring_match():
    job = _job(remote_type="on_site", location="Manchester, UK")
    profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": ["uk"]}
    assert _score_location(job, profile) == 100.0


def test_location_scores_0_on_no_match():
    job = _job(remote_type="on_site", location="Manchester")
    profile = {"remote_preference": None, "preferred_cities": ["london"], "preferred_countries": ["france"]}
    assert _score_location(job, profile) == 0.0


def test_location_remote_job_with_non_remote_preference_falls_back_to_city_check():
    job = _job(remote_type="remote", location="London")
    profile = {"remote_preference": "onsite", "preferred_cities": ["london"], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


# --- salary scoring ---

def test_salary_scores_100_when_job_salary_max_unset():
    job = _job(salary_max=None)
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_when_user_salary_min_unset():
    job = _job(salary_max=60000)
    assert _score_salary(job, {"salary_min": None, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_on_currency_mismatch():
    job = _job(salary_max=40000, currency="USD")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_when_job_max_meets_or_exceeds_user_min():
    job = _job(salary_max=60000, currency="GBP")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_50_within_15_percent_below_min():
    job = _job(salary_max=44000, currency="GBP")  # 44000 / 50000 = 0.88 -> within 15%
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 50.0


def test_salary_scores_0_beyond_15_percent_below_min():
    job = _job(salary_max=30000, currency="GBP")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 0.0


# --- compute_job_match ---

def test_weights_sum_to_one():
    assert round(sum(JOB_MATCH_WEIGHTS.values()), 10) == 1.0


def test_compute_job_match_adds_location_and_salary_categories():
    job = _job(remote_type="remote", salary_max=60000, currency="GBP")
    user_profile = {
        "remote_preference": "remote", "preferred_cities": [], "preferred_countries": [],
        "salary_min": 50000, "salary_currency": "GBP",
    }
    result = compute_job_match(RESUME_PROFILE, user_profile, job, ANALYSIS)
    assert result["categories"]["location"] == 100
    assert result["categories"]["salary"] == 100
    assert set(result["categories"]) == set(JOB_MATCH_WEIGHTS)


def test_compute_job_match_requirements_pass_through_from_compute_match():
    from app.core.matching import compute_match

    job = _job()
    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    base = compute_match(RESUME_PROFILE, ANALYSIS)
    result = compute_job_match(RESUME_PROFILE, user_profile, job, ANALYSIS)
    assert result["requirements"] == base["requirements"]


def test_compute_job_match_handles_empty_user_profile():
    job = _job()
    result = compute_job_match(RESUME_PROFILE, {}, job, ANALYSIS)
    assert result["categories"]["location"] == 100  # nothing to check -> 100
    assert result["categories"]["salary"] == 100
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_matching.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.job_matching'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/core/job_matching.py
from app.core.matching import compute_match
from app.models.job import Job

# The original 7 compute_match categories scaled down ~15% to make room
# for the 2 new job-specific categories below. Sums to 1.0 (tested).
JOB_MATCH_WEIGHTS = {
    "skills": 0.25, "experience": 0.17, "responsibilities": 0.13, "technology": 0.12,
    "education": 0.08, "keywords": 0.04, "ats_compatibility": 0.04,
    "location": 0.10, "salary": 0.07,
}

# A job's salary_max within this fraction of the user's salary_min still
# counts as a partial (50) match rather than a flat miss.
_SALARY_NEAR_FLOOR = 0.85

_REMOTE_ACCEPTING = {"remote", "any"}


def _score_location(job: Job, user_profile: dict) -> float:
    remote_preference = user_profile.get("remote_preference")
    preferred_cities = [c.lower() for c in (user_profile.get("preferred_cities") or [])]
    preferred_countries = [c.lower() for c in (user_profile.get("preferred_countries") or [])]

    if not remote_preference and not preferred_cities and not preferred_countries:
        return 100.0  # nothing to check -> nothing to violate

    if job.remote_type == "remote" and remote_preference in _REMOTE_ACCEPTING:
        return 100.0

    location_lower = (job.location or "").lower()
    if any(city in location_lower for city in preferred_cities):
        return 100.0
    if any(country in location_lower for country in preferred_countries):
        return 100.0

    return 0.0


def _score_salary(job: Job, user_profile: dict) -> float:
    salary_min = user_profile.get("salary_min")
    if job.salary_max is None or salary_min is None:
        return 100.0  # can't evaluate, don't penalize missing data

    user_currency = user_profile.get("salary_currency")
    if job.currency and user_currency and job.currency != user_currency:
        # Documented limitation: a same-number cross-currency comparison
        # (e.g. £50k vs $50k) would be actively misleading — not solved here.
        return 100.0

    if job.salary_max >= salary_min:
        return 100.0
    if job.salary_max >= salary_min * _SALARY_NEAR_FLOOR:
        return 50.0
    return 0.0


def compute_job_match(resume_profile: dict, user_profile: dict, job: Job, jd_analysis: dict) -> dict:
    """Wraps compute_match's 7 categories + requirements breakdown
    unchanged, adding `location`/`salary` on top and recombining with
    JOB_MATCH_WEIGHTS instead of matching.WEIGHTS."""
    base = compute_match(resume_profile, jd_analysis)

    categories = dict(base["categories"])
    categories["location"] = round(_score_location(job, user_profile))
    categories["salary"] = round(_score_salary(job, user_profile))

    overall_score = round(sum(categories[c] * JOB_MATCH_WEIGHTS[c] for c in JOB_MATCH_WEIGHTS))

    return {"overall_score": overall_score, "categories": categories, "requirements": base["requirements"]}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_matching.py -v`
Expected: PASS (18 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/job_matching.py backend/tests/test_job_matching.py
git commit -m "feat(backend): job_matching — compute_job_match with location + salary scoring"
```

---

### Task 6: `GET /api/jobs/{job_id}/match`

**Files:**
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_jobs_match_route.py`

**Interfaces:**
- Consumes: `compute_job_match` (Task 5), `analyze_job_description`/`JdAnalysisError` (`app/core/jd_analysis.py`, existing), `get_llm_provider`/`LLMProvider` (`app/core/llm_provider.py`, existing).
- Produces: the route itself — nothing downstream in this spec depends on it.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_jobs_match_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.jobs import router as jobs_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.user import User, UserRole

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": ["3+ years experience"], "experience_requirements": [], "education_requirements": [],
  "technologies": ["Docker"], "certifications": [], "keywords": [], "soft_skills": []
}"""

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_ANALYSIS_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


def _job(**overrides):
    defaults = dict(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
        description="Build things with Python and Docker.", requirements=[], skills=[],
        url="https://example.com/1",
    )
    defaults.update(overrides)
    return Job(**defaults)


@pytest.fixture()
def app_client(db_session):
    fake_llm = FakeLLMProvider()
    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, db_session, fake_llm


def test_match_404s_for_unknown_job(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{uuid.uuid4()}/match")
    assert resp.status_code == 404


def test_match_404s_when_no_resume(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 404
    assert "resume" in resp.json()["error"].lower()


def test_match_analyzes_caches_and_backfills_skills_and_requirements(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="c@example.com", password_hash="x", full_name="C", role=UserRole.USER)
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
    body = resp.json()["data"]
    assert "location" in body["categories"]
    assert "salary" in body["categories"]
    assert fake_llm.call_count == 1

    db_session.refresh(job)
    assert job.analysis["required_skills"] == ["Python"]
    assert job.analyzed_at is not None
    assert set(job.skills) == {"Python", "Docker"}
    assert job.requirements == ["3+ years experience"]


def test_match_second_request_reuses_cached_analysis(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="d@example.com", password_hash="x", full_name="D", role=UserRole.USER)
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
    client.get(f"/api/jobs/{job.id}/match")
    assert fake_llm.call_count == 1

    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    assert fake_llm.call_count == 1  # not called again


def test_match_returns_502_on_analysis_failure(app_client):
    client, db_session, fake_llm = app_client
    fake_llm.response = "not valid json"
    user = User(id=str(uuid.uuid4()), email="e@example.com", password_hash="x", full_name="E", role=UserRole.USER)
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

    db_session.refresh(job)
    assert job.analysis is None  # nothing cached on failure


def test_match_works_when_user_has_no_profile(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="f@example.com", password_hash="x", full_name="F", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()
    assert user.profile is None

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["categories"]["location"] == 100
    assert body["categories"]["salary"] == 100


def test_match_uses_stored_profile_preferences(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="g@example.com", password_hash="x", full_name="G", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    profile = UserProfile(user_id=user.id, preferred_cities=["Manchester"])
    db_session.add(profile)
    job = _job(location="Manchester City Centre")
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    assert resp.json()["data"]["categories"]["location"] == 100


def test_match_requires_authentication(app_client):
    client, db_session, fake_llm = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 401
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs_match_route.py -v`
Expected: FAIL with 404 on every request (route doesn't exist yet)

- [ ] **Step 3: Write the implementation**

In `backend/app/api/jobs.py`, update the imports and add the new route (append after `search_jobs`):

```python
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.job_matching import compute_job_match
from app.core.job_provider import JobProvider, JobProviderError, SUPPORTED_COUNTRIES, get_job_provider
from app.core.job_upsert import upsert_jobs
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.rate_limit import limiter
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.job import JobSearchParams
```

```python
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
        return {
            "remote_preference": None, "preferred_cities": [], "preferred_countries": [],
            "salary_min": None, "salary_currency": None,
        }
    return {
        "remote_preference": profile.remote_preference,
        "preferred_cities": profile.preferred_cities or [],
        "preferred_countries": profile.preferred_countries or [],
        "salary_min": profile.salary_min,
        "salary_currency": profile.salary_currency,
    }


@router.get("/{job_id}/match")
@limiter.limit("10/minute")
async def match_job(
    request: Request,
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    if job.analysis is None:
        try:
            analysis = await analyze_job_description(llm, job.description)
        except JdAnalysisError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        job.analysis = analysis
        job.analyzed_at = utcnow()
        job.skills = _dedupe(analysis["required_skills"] + analysis["preferred_skills"] + analysis["technologies"])
        job.requirements = _dedupe(
            analysis["qualifications"] + analysis["experience_requirements"] + analysis["education_requirements"]
        )
        db.commit()
        db.refresh(job)

    result = compute_job_match(
        resume.structured_profile or {}, _user_profile_dict(current_user.profile), job, job.analysis
    )
    return {"data": result, "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jobs_match_route.py -v`
Expected: PASS (9 tests)

Also run the full backend suite to confirm nothing else broke:

Run: `pytest -v` (from `backend/`)
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/jobs.py backend/tests/test_jobs_match_route.py
git commit -m "feat(backend): GET /api/jobs/{job_id}/match"
```

---

### Task 7: Extend `GET /api/jobs/search` with dedup collapse + `source_count`

**Files:**
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/tests/test_jobs_search_route.py`

**Interfaces:**
- Consumes: `resolve_canonical`, `count_sources` (Task 3).
- Produces: `search_jobs` response's `data.jobs[]` entries now include `experience_level` and `source_count`, and duplicates collapse to their canonical job — no other route depends on this.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_jobs_search_route.py`:

```python
def test_search_collapses_duplicate_across_sources_to_one_result_with_source_count(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))

    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1", title="Engineer")], total_results=1, page=1
    )
    resp1 = client.get("/api/jobs/search")
    assert len(resp1.json()["data"]["jobs"]) == 1

    fake_provider.result = JobSearchResult(
        jobs=[
            NormalizedJob(
                external_id="1", source="indeed", title="Engineer", company="Acme",
                location="London", description="Build things.", url="https://example.com/indeed/1",
            )
        ],
        total_results=1, page=1,
    )
    resp2 = client.get("/api/jobs/search")
    body = resp2.json()["data"]
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["source"] == "adzuna"  # first-seen stays canonical
    assert body["jobs"][0]["source_count"] == 2


def test_search_result_includes_experience_level(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1", title="Senior Engineer")], total_results=1, page=1
    )
    resp = client.get("/api/jobs/search")
    assert resp.json()["data"]["jobs"][0]["experience_level"] == "senior"


def test_search_non_duplicate_jobs_each_have_source_count_one(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1"), _normalized(external_id="2")], total_results=2, page=1
    )
    resp = client.get("/api/jobs/search")
    body = resp.json()["data"]
    assert len(body["jobs"]) == 2
    assert all(j["source_count"] == 1 for j in body["jobs"])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs_search_route.py -v`
Expected: FAIL — `KeyError: 'source_count'` / `KeyError: 'experience_level'`

- [ ] **Step 3: Write the implementation**

In `backend/app/api/jobs.py`, add the import and update `_serialize` and `search_jobs`:

```python
from app.core.job_dedup import count_sources, resolve_canonical
```

```python
def _serialize(job: Job, source_count: int) -> dict:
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
    }
```

```python
    jobs = upsert_jobs(db, result.jobs)

    # Resolve every result to its canonical job and collapse to unique
    # canonicals, preserving first-appearance order — a page can otherwise
    # show the same canonical job twice if two of its duplicates both
    # appear in one search's raw results. total_results/page stay Adzuna's
    # own corpus-wide numbers, unaffected by this display-level collapse.
    canonical_jobs: list[Job] = []
    seen_ids: set[str] = set()
    for job in jobs:
        canonical = resolve_canonical(db, job)
        if canonical.id not in seen_ids:
            seen_ids.add(canonical.id)
            canonical_jobs.append(canonical)

    return {
        "data": {
            "jobs": [_serialize(job, count_sources(db, job.id)) for job in canonical_jobs],
            "total_results": result.total_results,
            "page": result.page,
        },
        "error": None,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jobs_search_route.py -v`
Expected: PASS (all tests, including the 3 new ones)

Run the full backend suite one final time:

Run: `pytest -v` (from `backend/`)
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/jobs.py backend/tests/test_jobs_search_route.py
git commit -m "feat(backend): dedup-collapse + source_count in GET /api/jobs/search"
```
