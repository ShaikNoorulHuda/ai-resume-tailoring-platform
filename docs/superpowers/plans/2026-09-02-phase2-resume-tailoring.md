# Phase 2 Spec 4: AI Resume Tailoring, PDF Generation & Versioning — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user generate an AI-tailored, ATS-friendly version of their resume for a specific job description, download it as a PDF, and manage a version history per job description.

**Architecture:** One LLM call rewrites only the resume's free-text content (summary, bullet wording, skill selection) while every factual field (employer, dates, degree, institution) is locked and copied verbatim from the source resume, never sent to the LLM as editable. A pure-Python validator checks the merged result against the source afterward as a safety net. Scoring reuses Spec 3's `compute_ats_score`/`compute_match` unchanged. PDF rendering is a small template-engine abstraction over `fpdf2` (already a dependency), one template (`classic_ats`) for now.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, `fpdf2` (PDF rendering), `pypdf` (test verification), Anthropic (via existing `LLMProvider`), Next.js/TypeScript frontend.

## Global Constraints

- Response envelope `{"data": ..., "error": ...}` everywhere; error paths `raise HTTPException(...)`, never a hand-rolled envelope.
- Every route derives rows from `current_user.id`, filtered directly in the query — never a bare id lookup followed by a separate ownership check (`_get_owned_jd`/`_get_owned_version` helpers).
- CSRF (`X-Requested-With: career-intel-frontend`) required on the two mutating routes this spec adds: `POST /{id}/tailor` and `DELETE /api/resume-versions/{id}`. Every `GET` route omits it.
- Rate limit `@limiter.limit("10/minute")` on `POST /{id}/tailor` from the start (it calls the LLM twice in the worst case — analyze + tailor — and costs real money per call).
- `app/core/tailoring.py`'s `_merge` and `validate_no_fabrication` take zero FastAPI/SQLAlchemy imports — pure functions of plain dicts, directly unit-testable, no mocking, no DB fixture. Same for `app/pdf/*.py`.
- A `ResumeVersion`'s `structured_profile`/`ats_score`/`match_result` are frozen at creation time — never recomputed live, unlike Spec 3's always-fresh match/ATS routes.
- `version_number` is 1-indexed, computed per `(user_id, job_description_id)` at creation time — not a DB-enforced unique constraint, just a display/ordering convenience (`id` is the real primary key every route addresses).
- Postgres-portable schema: new columns use `JSON`/`DateTime`/`Integer`/`String`, no native `ARRAY`/`JSONB`.
- `LLMProvider.complete()` (Spec 2) is the only LLM entry point — no new provider classes, no structured/JSON-mode SDK features.
- **Route declaration order matters** in the new `app/api/resume_versions.py`: the literal path `GET /compare` must be declared **before** the generic `GET /{version_id}` in the file, or FastAPI matches `/compare` against `{version_id}` first and it 404s as "not found" instead of reaching the compare handler.
- Anti-fabrication is architectural, not just prompted: `personal_information`, every experience/education entry's employer/title/dates/degree/institution, `certifications`, `languages`, `achievements` are copied verbatim from the source resume and never appear in the LLM's editable input — `validate_no_fabrication` is the safety net if that discipline is ever violated by a merge bug, not the primary defense.

---

### Task 1: `ResumeVersion` model, migration, `JobDescription` relationship

**Files:**
- Create: `backend/app/models/resume_version.py`
- Modify: `backend/app/models/job_description.py`
- Create: `backend/migrations/versions/0005_resume_versions.py`
- Test: `backend/tests/test_resume_version_model.py`

**Interfaces:**
- Consumes: nothing (pure model/migration).
- Produces: `ResumeVersion` model — Tasks 5-8 create/read/delete rows through it. `JobDescription.resume_versions` relationship (cascade delete) — Task 7's JD-delete-cascade test depends on it.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_resume_version_model.py
import uuid

from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


def test_create_resume_version_and_access_via_job_description_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()), email="rv-owner@example.com", password_hash="x", full_name="RV Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    jd = JobDescription(user_id=user.id, title="Backend Engineer", source="pasted", raw_text="Build APIs.")
    db_session.add(jd)
    db_session.commit()

    version = ResumeVersion(
        user_id=user.id,
        job_description_id=jd.id,
        version_number=1,
        structured_profile={"summary": "tailored"},
        ats_score={"score": 80, "issues": []},
        match_result={"overall_score": 75, "categories": {}, "requirements": []},
        pdf_storage_path="some-uuid.pdf",
    )
    db_session.add(version)
    db_session.commit()

    fetched_jd = db_session.get(JobDescription, jd.id)
    assert len(fetched_jd.resume_versions) == 1
    assert fetched_jd.resume_versions[0].version_number == 1
    assert fetched_jd.resume_versions[0].structured_profile == {"summary": "tailored"}


def test_resume_version_deleted_when_job_description_deleted(db_session):
    user = User(
        id=str(uuid.uuid4()), email="rv-cascade@example.com", password_hash="x", full_name="Cascade",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()
    db_session.add(ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="x.pdf",
    ))
    db_session.commit()

    db_session.delete(jd)
    db_session.commit()

    remaining = db_session.query(ResumeVersion).count()
    assert remaining == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resume_version_model.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.resume_version'`

- [ ] **Step 3: Write `backend/app/models/resume_version.py`**

```python
from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.database import Base

if TYPE_CHECKING:
    from app.models.job_description import JobDescription


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_description_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_descriptions.id"), nullable=False, index=True
    )

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    structured_profile: Mapped[dict] = mapped_column(JSON, nullable=False)
    ats_score: Mapped[dict] = mapped_column(JSON, nullable=False)
    match_result: Mapped[dict] = mapped_column(JSON, nullable=False)
    pdf_storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    job_description: Mapped["JobDescription"] = relationship(back_populates="resume_versions")
```

- [ ] **Step 4: Add the reverse relationship to `backend/app/models/job_description.py`**

Change the `TYPE_CHECKING` block:

```python
if TYPE_CHECKING:
    from app.models.resume_version import ResumeVersion
    from app.models.user import User
```

Add a new relationship at the end of the `JobDescription` class (after the existing `user` relationship):

```python
    resume_versions: Mapped[list["ResumeVersion"]] = relationship(
        back_populates="job_description", cascade="all, delete-orphan"
    )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_resume_version_model.py -v`
Expected: PASS (2/2)

- [ ] **Step 6: Write the migration `backend/migrations/versions/0005_resume_versions.py`**

```python
"""add resume_versions table

Revision ID: 9d2b6f14e7a3
Revises: 3f91c2a8d4e7
Create Date: 2026-09-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9d2b6f14e7a3'
down_revision: Union[str, None] = '3f91c2a8d4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('resume_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('job_description_id', sa.String(length=36), nullable=False),
    sa.Column('version_number', sa.Integer(), nullable=False),
    sa.Column('structured_profile', sa.JSON(), nullable=False),
    sa.Column('ats_score', sa.JSON(), nullable=False),
    sa.Column('match_result', sa.JSON(), nullable=False),
    sa.Column('pdf_storage_path', sa.String(length=500), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_description_id'], ['job_descriptions.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_resume_versions_user_id', 'resume_versions', ['user_id'])
    op.create_index('ix_resume_versions_job_description_id', 'resume_versions', ['job_description_id'])


def downgrade() -> None:
    op.drop_index('ix_resume_versions_job_description_id', table_name='resume_versions')
    op.drop_index('ix_resume_versions_user_id', table_name='resume_versions')
    op.drop_table('resume_versions')
```

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 201 passed, 2 skipped, 0 failed (199 existing + 2 new).

- [ ] **Step 8: Commit**

```bash
git add backend/app/models/resume_version.py backend/app/models/job_description.py backend/migrations/versions/0005_resume_versions.py backend/tests/test_resume_version_model.py
git commit -m "feat(backend): ResumeVersion model + migration 0005"
```

---

### Task 2: `tailoring.py` — pure merge & anti-fabrication validation

**Files:**
- Create: `backend/app/core/tailoring.py`
- Test: `backend/tests/test_tailoring.py`

**Interfaces:**
- Consumes: nothing (pure functions).
- Produces: `_merge(source: dict, llm_output: dict) -> dict`, `validate_no_fabrication(tailored: dict, source: dict) -> list[str]` — Task 3's `generate_tailored_profile` calls both in sequence.

**Fixture data** (both used across this task's tests and Task 3's):

```python
SOURCE_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Worked on stuff."},
        {"title": "Junior Engineer", "company": "Beta Corp", "start_date": "2018", "end_date": "2020", "description": "Helped with things."},
    ],
    "projects": ["Built a CLI tool.", "Wrote a blog scraper."],
    "skills": {"programming": ["Python", "Go"], "cloud": ["AWS"], "data": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}
```

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_tailoring.py
from app.core.tailoring import _merge, validate_no_fabrication

SOURCE_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Worked on stuff."},
        {"title": "Junior Engineer", "company": "Beta Corp", "start_date": "2018", "end_date": "2020", "description": "Helped with things."},
    ],
    "projects": ["Built a CLI tool.", "Wrote a blog scraper."],
    "skills": {"programming": ["Python", "Go"], "cloud": ["AWS"], "data": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}


def test_merge_reorders_and_omits_experience_by_index():
    llm_output = {
        "summary": "Backend engineer focused on APIs.",
        "experience_order": [0],
        "experience_descriptions": {"0": "Led API development."},
        "education_order": [0],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert len(merged["experience"]) == 1
    assert merged["experience"][0]["title"] == "Engineer"
    assert merged["experience"][0]["company"] == "Acme"
    assert merged["experience"][0]["description"] == "Led API development."
    assert merged["projects"] == []


def test_merge_reorders_experience_entries():
    llm_output = {
        "summary": SOURCE_PROFILE["summary"],
        "experience_order": [1, 0],
        "experience_descriptions": {},
        "education_order": [0],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert [e["company"] for e in merged["experience"]] == ["Beta Corp", "Acme"]
    # descriptions unchanged when not overridden
    assert merged["experience"][0]["description"] == "Helped with things."


def test_merge_rewrites_project_text_by_index():
    llm_output = {
        "summary": SOURCE_PROFILE["summary"],
        "experience_order": [],
        "experience_descriptions": {},
        "education_order": [],
        "projects_order": [1, 0],
        "projects_descriptions": {"1": "Automated data collection with a scraper."},
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert merged["projects"] == ["Automated data collection with a scraper.", "Built a CLI tool."]


def test_merge_locked_fields_always_copied_verbatim_regardless_of_llm_output():
    llm_output = {
        "summary": "New summary",
        "experience_order": [],
        "experience_descriptions": {},
        "education_order": [],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
        # even if a rogue LLM response includes these keys, _merge never reads them
        "personal_information": {"name": "Someone Else"},
        "certifications": ["Fake Cert"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert merged["personal_information"] == SOURCE_PROFILE["personal_information"]
    assert merged["certifications"] == SOURCE_PROFILE["certifications"]
    assert merged["languages"] == SOURCE_PROFILE["languages"]
    assert merged["achievements"] == SOURCE_PROFILE["achievements"]


def test_merge_missing_llm_fields_default_to_empty_or_source():
    merged = _merge(SOURCE_PROFILE, {})
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert merged["experience"] == []
    assert merged["education"] == []
    assert merged["projects"] == []
    assert merged["skills"] == SOURCE_PROFILE["skills"]


def test_validate_no_fabrication_passes_clean_merge():
    llm_output = {
        "summary": "Backend engineer focused on APIs.",
        "experience_order": [0],
        "experience_descriptions": {"0": "Led API development."},
        "education_order": [0],
        "projects_order": [0],
        "skills": {"programming": ["Python"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []},
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert validate_no_fabrication(merged, SOURCE_PROFILE) == []


def test_validate_no_fabrication_catches_invented_company():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [0], "education_order": [], "projects_order": [], "skills": {}})
    tailored["experience"][0]["company"] = "MegaCorp International"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("experience entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_date():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [0], "education_order": [], "projects_order": [], "skills": {}})
    tailored["experience"][0]["start_date"] = "1999"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("experience entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_education_institution():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [0], "projects_order": [], "skills": {}})
    tailored["education"][0]["institution"] = "Fictional University"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("education entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_invented_skill():
    tailored = _merge(SOURCE_PROFILE, {
        "experience_order": [], "education_order": [], "projects_order": [],
        "skills": {"programming": ["Python", "Rust"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []},
    })
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("skills not present in source" in v and "Rust" in v for v in violations)


def test_validate_no_fabrication_allows_skill_recategorization():
    # "AWS" moves from cloud to tools — still a source string, just a different category
    tailored = _merge(SOURCE_PROFILE, {
        "experience_order": [], "education_order": [], "projects_order": [],
        "skills": {"programming": ["Python", "Go"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": ["AWS"]},
    })
    assert validate_no_fabrication(tailored, SOURCE_PROFILE) == []


def test_validate_no_fabrication_catches_more_projects_than_source():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [], "projects_order": [0, 1], "skills": {}})
    tailored["projects"].append("A third project that was never in the source.")
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("more project entries than source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_personal_information():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [], "projects_order": [], "skills": {}})
    tailored["personal_information"] = {**tailored["personal_information"], "email": "hacked@example.com"}
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("personal_information was changed" in v for v in violations)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tailoring.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.tailoring'`

- [ ] **Step 3: Write `backend/app/core/tailoring.py`** (this task only — `_merge` and `validate_no_fabrication`; Task 3 appends `generate_tailored_profile` to this same file)

```python
_LOCKED_EXPERIENCE_FIELDS = ("title", "company", "start_date", "end_date")
_LOCKED_EDUCATION_FIELDS = ("degree", "institution", "start_date", "end_date")


def _reordered_entries(source_list: list, order: list, overrides: dict | None, override_field: str) -> list:
    result = []
    overrides = overrides or {}
    for idx in order:
        if not (isinstance(idx, int) and 0 <= idx < len(source_list)):
            continue
        entry = dict(source_list[idx])
        override = overrides.get(str(idx))
        if override is not None:
            entry[override_field] = override
        result.append(entry)
    return result


def _merge(source: dict, llm_output: dict) -> dict:
    """Reassembles a full structured_profile-shaped dict: rewritable
    fields (summary, experience/project text, skills selection) come from
    llm_output; every locked field (personal_information, employer/dates/
    degree/institution, certifications, languages, achievements) is
    copied verbatim from source and llm_output is never even read for
    those keys — the LLM literally cannot overwrite them through this
    function, regardless of what a rogue response contains."""
    source_experience = source.get("experience") or []
    source_education = source.get("education") or []
    source_projects = source.get("projects") or []

    experience = _reordered_entries(
        source_experience, llm_output.get("experience_order") or [], llm_output.get("experience_descriptions"), "description"
    )
    education = [
        dict(source_education[i])
        for i in (llm_output.get("education_order") or [])
        if isinstance(i, int) and 0 <= i < len(source_education)
    ]

    projects_order = llm_output.get("projects_order") or []
    projects_descriptions = llm_output.get("projects_descriptions") or {}
    projects = []
    for idx in projects_order:
        if not (isinstance(idx, int) and 0 <= idx < len(source_projects)):
            continue
        projects.append(projects_descriptions.get(str(idx), source_projects[idx]))

    skills = llm_output.get("skills")
    if not isinstance(skills, dict):
        skills = source.get("skills") or {}

    summary = llm_output.get("summary")
    if not isinstance(summary, str):
        summary = source.get("summary")

    return {
        "personal_information": source.get("personal_information") or {},
        "summary": summary,
        "education": education,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": source.get("certifications") or [],
        "languages": source.get("languages") or [],
        "achievements": source.get("achievements") or [],
    }


def _flatten_skill_strings(skills: dict) -> set[str]:
    flat: set[str] = set()
    for values in (skills or {}).values():
        for item in values or []:
            flat.add(item)
    return flat


def validate_no_fabrication(tailored: dict, source: dict) -> list[str]:
    """Pure safety-net check: every fact in `tailored` must trace back to
    `source`. Returns a list of violation strings (empty = clean)."""
    violations: list[str] = []

    if tailored.get("personal_information") != (source.get("personal_information") or {}):
        violations.append("personal_information was changed")
    for field in ("certifications", "languages", "achievements"):
        if (tailored.get(field) or []) != (source.get(field) or []):
            violations.append(f"{field} was changed")

    source_experience = source.get("experience") or []
    for entry in tailored.get("experience") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EXPERIENCE_FIELDS) for src in source_experience
        )
        if not match:
            violations.append(f"experience entry not found in source: {entry.get('title')!r} at {entry.get('company')!r}")

    source_education = source.get("education") or []
    for entry in tailored.get("education") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EDUCATION_FIELDS) for src in source_education
        )
        if not match:
            violations.append(f"education entry not found in source: {entry.get('degree')!r} at {entry.get('institution')!r}")

    source_project_count = len(source.get("projects") or [])
    if len(tailored.get("projects") or []) > source_project_count:
        violations.append("more project entries than source had")

    source_skills = _flatten_skill_strings(source.get("skills") or {})
    tailored_skills = _flatten_skill_strings(tailored.get("skills") or {})
    invented = tailored_skills - source_skills
    if invented:
        violations.append(f"skills not present in source: {sorted(invented)}")

    return violations
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tailoring.py -v`
Expected: PASS (13/13)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 214 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/tailoring.py backend/tests/test_tailoring.py
git commit -m "feat(backend): tailoring.py — pure merge + anti-fabrication validation"
```

---

### Task 3: `tailoring.py` — LLM orchestration (`generate_tailored_profile`)

**Files:**
- Modify: `backend/app/core/tailoring.py` (append)
- Test: `backend/tests/test_tailoring.py` (append)

**Interfaces:**
- Consumes: `LLMProvider.complete()` (Spec 2), `_merge`/`validate_no_fabrication` (Task 2, same file).
- Produces: `TailoringError` exception, `async def generate_tailored_profile(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> dict` — Task 5's `POST /{id}/tailor` route calls this.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_tailoring.py`:

```python
import pytest

from app.core.llm_provider import LLMProvider
from app.core.tailoring import TailoringError, generate_tailored_profile

VALID_TAILOR_JSON = """{
  "summary": "Backend engineer focused on APIs.",
  "experience_order": [0],
  "experience_descriptions": {"0": "Led API development."},
  "education_order": [0],
  "projects_order": [0],
  "skills": {"programming": ["Python"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []}
}"""


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_TAILOR_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


@pytest.mark.asyncio
async def test_generate_tailored_profile_returns_clean_merged_profile():
    llm = FakeLLMProvider()
    result = await generate_tailored_profile(llm, SOURCE_PROFILE, {"required_skills": ["Python"]})
    assert result["summary"] == "Backend engineer focused on APIs."
    assert result["experience"][0]["description"] == "Led API development."
    assert result["experience"][0]["company"] == "Acme"  # locked field preserved
    assert llm.call_count == 1


@pytest.mark.asyncio
async def test_generate_tailored_profile_strips_markdown_fences():
    llm = FakeLLMProvider(response=f"```json\n{VALID_TAILOR_JSON}\n```")
    result = await generate_tailored_profile(llm, SOURCE_PROFILE, {})
    assert result["summary"] == "Backend engineer focused on APIs."


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_invalid_json():
    llm = FakeLLMProvider(response="not valid json")
    with pytest.raises(TailoringError, match="not valid JSON"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_non_object_json():
    llm = FakeLLMProvider(response="[1, 2, 3]")
    with pytest.raises(TailoringError, match="not a JSON object"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_fabricated_skill():
    fabricated_json = VALID_TAILOR_JSON.replace('"Python"', '"Python", "Rust"')
    llm = FakeLLMProvider(response=fabricated_json)
    with pytest.raises(TailoringError, match="fabrication check"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tailoring.py -v`
Expected: FAIL — `ImportError: cannot import name 'TailoringError'`

- [ ] **Step 3: Append to `backend/app/core/tailoring.py`**

```python
import json

from app.core.llm_provider import LLMProvider

SYSTEM_PROMPT = """You are a resume tailoring assistant. You will be given a job description's structured analysis and a list of the candidate's existing resume content, each item identified by its index. Rewrite ONLY what is provided to make it more relevant to the job.

Rules:
- Do not invent new companies, job titles, dates, degrees, institutions, or skills not already listed.
- You may rewrite the professional summary.
- You may rewrite experience and project text to emphasize relevant work, using only facts implied by the original text.
- You may reorder experience, education, and project entries by index (most relevant first).
- You may omit an entry by leaving its index out of the corresponding "_order" list.
- You may reorder or recategorize skills, but only using skill strings that already appear in the provided skills list — never add a new skill string.

Return ONLY a JSON object with exactly these keys:
summary (string), experience_order (list of integers), experience_descriptions (object mapping index-as-string to new text, only for indices you changed), education_order (list of integers), projects_order (list of integers), projects_descriptions (object mapping index-as-string to new text, only for indices you changed), skills (object with the same category keys you were given, each a list of strings drawn only from the skills you were given).

Do not include any text outside the JSON object — no markdown code fences, no explanation, just the raw JSON object."""


class TailoringError(Exception):
    """Raised when the LLM response can't be parsed/merged into a valid, fabrication-free tailored profile."""


def _build_user_prompt(resume_profile: dict, jd_analysis: dict) -> str:
    experience = [
        {"index": i, "description": e.get("description")}
        for i, e in enumerate(resume_profile.get("experience") or [])
    ]
    projects = [
        {"index": i, "text": p}
        for i, p in enumerate(resume_profile.get("projects") or [])
    ]
    payload = {
        "job_description_analysis": jd_analysis,
        "summary": resume_profile.get("summary"),
        "experience": experience,
        "education_count": len(resume_profile.get("education") or []),
        "projects": projects,
        "skills": resume_profile.get("skills") or {},
    }
    return json.dumps(payload)


async def generate_tailored_profile(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> dict:
    user_prompt = _build_user_prompt(resume_profile, jd_analysis)
    response = await llm.complete(system=SYSTEM_PROMPT, user=user_prompt, max_tokens=4096)
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    try:
        llm_output = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise TailoringError(f"LLM response was not valid JSON: {exc}") from exc
    if not isinstance(llm_output, dict):
        raise TailoringError("LLM response was not a JSON object")

    tailored = _merge(resume_profile, llm_output)
    violations = validate_no_fabrication(tailored, resume_profile)
    if violations:
        raise TailoringError("Tailored resume failed fabrication check: " + "; ".join(violations))

    return tailored
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tailoring.py -v`
Expected: PASS (18/18)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 219 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/tailoring.py backend/tests/test_tailoring.py
git commit -m "feat(backend): tailoring.py — LLM orchestration (generate_tailored_profile)"
```

---

### Task 4: PDF template engine (`app/pdf/`)

**Files:**
- Create: `backend/app/pdf/__init__.py`
- Create: `backend/app/pdf/base.py`
- Create: `backend/app/pdf/classic_ats.py`
- Test: `backend/tests/test_pdf_classic_ats.py`

**Interfaces:**
- Consumes: a `structured_profile`-shaped dict (same shape `ResumeVersion.structured_profile` stores).
- Produces: `ResumeTemplate` ABC, `ClassicAtsTemplate.render(profile: dict) -> bytes`, `TEMPLATES: dict[str, ResumeTemplate]` registry — Task 5's tailor route calls `TEMPLATES["classic_ats"].render(...)`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_pdf_classic_ats.py
from io import BytesIO

from pypdf import PdfReader

from app.pdf.classic_ats import ClassicAtsTemplate

FULL_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer with a track record of shipping reliable systems.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {"title": "Senior Engineer", "company": "Acme Corp", "start_date": "2020", "end_date": "Present", "description": "Led migration of 12 services to Kubernetes."},
    ],
    "projects": ["Built an internal CLI tool used by 30 engineers."],
    "skills": {"programming": ["Python", "Go"], "data": [], "cloud": ["AWS"], "ai_ml": [], "databases": [], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None,
    "education": [],
    "experience": [],
    "projects": [],
    "skills": {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [],
    "languages": [],
    "achievements": [],
}


def test_render_full_profile_produces_valid_pdf_with_expected_content():
    pdf_bytes = ClassicAtsTemplate().render(FULL_PROFILE)
    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 0

    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1
    text = reader.pages[0].extract_text()
    assert "Jane Doe" in text
    assert "Senior Engineer" in text
    assert "Acme Corp" in text
    assert "State University" in text
    assert "Python" in text


def test_render_empty_profile_does_not_crash_and_still_produces_a_page():
    pdf_bytes = ClassicAtsTemplate().render(EMPTY_PROFILE)
    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1


def test_render_falls_back_to_generic_heading_when_name_missing():
    pdf_bytes = ClassicAtsTemplate().render(EMPTY_PROFILE)
    reader = PdfReader(BytesIO(pdf_bytes))
    text = reader.pages[0].extract_text()
    assert "Resume" in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_pdf_classic_ats.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.pdf'`

- [ ] **Step 3: Write `backend/app/pdf/__init__.py`** (empty, makes `app.pdf` a package)

```python
```

- [ ] **Step 4: Write `backend/app/pdf/base.py`**

```python
from abc import ABC, abstractmethod


class ResumeTemplate(ABC):
    @abstractmethod
    def render(self, profile: dict) -> bytes:
        """Renders a structured_profile-shaped dict into PDF bytes."""
        raise NotImplementedError
```

- [ ] **Step 5: Write `backend/app/pdf/classic_ats.py`**

```python
from fpdf import FPDF, XPos, YPos

from app.pdf.base import ResumeTemplate

_MARGIN = 15
_NAME_SIZE = 16
_HEADING_SIZE = 12
_BODY_SIZE = 10


class ClassicAtsTemplate(ResumeTemplate):
    """Single-column, standard section headings (Summary / Experience /
    Education / Skills / Projects / Certifications). Selectable text
    (fpdf2's default rendering, never rasterized), no tables, no
    multi-column layout, no graphics — ATS-safe per master-prompt §13."""

    def render(self, profile: dict) -> bytes:
        pdf = FPDF()
        pdf.set_margins(_MARGIN, _MARGIN, _MARGIN)
        pdf.set_auto_page_break(auto=True, margin=_MARGIN)
        pdf.add_page()

        personal = profile.get("personal_information") or {}
        pdf.set_font("Helvetica", style="B", size=_NAME_SIZE)
        pdf.cell(w=0, h=8, text=personal.get("name") or "Resume", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        contact_parts = [p for p in (personal.get("email"), personal.get("phone")) if p]
        if contact_parts:
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.cell(w=0, h=6, text=" | ".join(contact_parts), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        summary = profile.get("summary")
        if summary:
            self._section(pdf, "Summary")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=summary, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        experience = profile.get("experience") or []
        if experience:
            self._section(pdf, "Experience")
            for entry in experience:
                self._experience_entry(pdf, entry)

        education = profile.get("education") or []
        if education:
            self._section(pdf, "Education")
            for entry in education:
                self._education_entry(pdf, entry)

        skills = profile.get("skills") or {}
        flat_skills = [s for values in skills.values() for s in values]
        if flat_skills:
            self._section(pdf, "Skills")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=", ".join(flat_skills), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        projects = profile.get("projects") or []
        if projects:
            self._section(pdf, "Projects")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            for project in projects:
                pdf.multi_cell(w=0, h=5, text=f"- {project}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        certifications = profile.get("certifications") or []
        if certifications:
            self._section(pdf, "Certifications")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=", ".join(certifications), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        return bytes(pdf.output())

    def _section(self, pdf: FPDF, title: str) -> None:
        pdf.ln(3)
        pdf.set_font("Helvetica", style="B", size=_HEADING_SIZE)
        pdf.cell(w=0, h=7, text=title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_draw_color(200, 200, 200)
        pdf.line(pdf.get_x(), pdf.get_y(), pdf.w - _MARGIN, pdf.get_y())
        pdf.ln(2)

    def _experience_entry(self, pdf: FPDF, entry: dict) -> None:
        pdf.set_font("Helvetica", style="B", size=_BODY_SIZE)
        title_line = entry.get("title") or ""
        company = entry.get("company")
        if company:
            title_line = f"{title_line} - {company}"
        pdf.cell(w=0, h=5, text=title_line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        dates = " - ".join(d for d in (entry.get("start_date"), entry.get("end_date")) if d)
        if dates:
            pdf.set_font("Helvetica", style="I", size=_BODY_SIZE - 1)
            pdf.cell(w=0, h=5, text=dates, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        description = entry.get("description")
        if description:
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=description, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)

    def _education_entry(self, pdf: FPDF, entry: dict) -> None:
        pdf.set_font("Helvetica", style="B", size=_BODY_SIZE)
        degree_line = entry.get("degree") or ""
        institution = entry.get("institution")
        if institution:
            degree_line = f"{degree_line} - {institution}"
        pdf.cell(w=0, h=5, text=degree_line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        dates = " - ".join(d for d in (entry.get("start_date"), entry.get("end_date")) if d)
        if dates:
            pdf.set_font("Helvetica", style="I", size=_BODY_SIZE - 1)
            pdf.cell(w=0, h=5, text=dates, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)


TEMPLATES: dict[str, ResumeTemplate] = {"classic_ats": ClassicAtsTemplate()}
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_pdf_classic_ats.py -v`
Expected: PASS (3/3)

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 222 passed, 2 skipped, 0 failed.

- [ ] **Step 8: Commit**

```bash
git add backend/app/pdf/ backend/tests/test_pdf_classic_ats.py
git commit -m "feat(backend): PDF template engine — ClassicAtsTemplate via fpdf2"
```

---

### Task 5: `POST /api/job-descriptions/{id}/tailor` route

**Files:**
- Modify: `backend/app/api/job_descriptions.py`
- Test: `backend/tests/test_job_description_tailor_route.py`

**Interfaces:**
- Consumes: `generate_tailored_profile`/`TailoringError` (Task 3), `TEMPLATES` (Task 4), `compute_ats_score` (Spec 3), `compute_match` (Spec 3), `ResumeVersion` (Task 1), `StorageProvider`/`get_storage` (Spec 1).
- Produces: `POST /api/job-descriptions/{id}/tailor` — Task 9's frontend proxy calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_tailor_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

VALID_TAILOR_JSON = """{
  "summary": "Backend engineer focused on Python APIs.",
  "experience_order": [0],
  "experience_descriptions": {"0": "Led API development in Python."},
  "education_order": [0],
  "projects_order": [],
  "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []}
}"""

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": [], "experience_requirements": [], "education_requirements": [],
  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []
}"""

PROFILE = {
    "personal_information": {"name": "Jane", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer.",
    "education": [{"degree": "BS CS", "institution": "State U", "start_date": "2016", "end_date": "2020"}],
    "experience": [{"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Worked on stuff."}],
    "projects": [], "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


class FakeLLMProvider(LLMProvider):
    def __init__(self, tailor_response: str = VALID_TAILOR_JSON, analysis_response: str = VALID_ANALYSIS_JSON):
        self.tailor_response = tailor_response
        self.analysis_response = analysis_response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        # jd_analysis system prompt starts differently from tailoring's — route on that
        if "job description analyzer" in system:
            return self.analysis_response
        return self.tailor_response


@pytest.fixture()
def app_client(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="tailor@example.com", password_hash="x", full_name="Tailor", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()

    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    jd = JobDescription(user_id=user.id, title="Backend Role", source="pasted", raw_text="Python backend role.")
    db_session.add(jd)
    db_session.commit()

    fake_llm = FakeLLMProvider()
    storage = LocalStorage(str(tmp_path))

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, jd, fake_llm, storage, db_session


def test_tailor_creates_version_with_scores_and_pdf(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["version_number"] == 1
    assert body["structured_profile"]["summary"] == "Backend engineer focused on Python APIs."
    assert body["structured_profile"]["experience"][0]["company"] == "Acme"  # locked field preserved
    assert "score" in body["ats_result"]
    assert "overall_score" in body["match_result"]

    versions = db_session.query(ResumeVersion).all()
    assert len(versions) == 1
    assert storage.read(versions[0].pdf_storage_path)  # PDF bytes were actually written
    assert fake_llm.call_count == 2  # one analyze call + one tailor call


def test_tailor_reuses_cached_analysis_without_reanalyzing(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 2  # cached analyze (0 more calls) + 1 tailor call


def test_tailor_increments_version_number_on_regenerate(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    first = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    second = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    assert first["version_number"] == 1
    assert second["version_number"] == 2
    assert first["id"] != second["id"]


def test_tailor_404s_when_no_resume(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    jd2 = JobDescription(user_id=other.id, title="No Resume JD", source="pasted", raw_text="text")
    db_session.add(jd2)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.post(f"/api/job-descriptions/{jd2.id}/tailor", headers=CSRF)
    assert resp.status_code == 404


def test_tailor_404s_for_non_owner(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 404


def test_tailor_requires_csrf(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor")
    assert resp.status_code == 403


def test_tailor_returns_502_and_creates_no_version_on_fabrication(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    fake_llm.tailor_response = VALID_TAILOR_JSON.replace('"Python"', '"Python", "Rust"')
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 502
    assert db_session.query(ResumeVersion).count() == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_tailor_route.py -v`
Expected: FAIL — 404 on a route that doesn't exist yet.

- [ ] **Step 3: Add the route to `backend/app/api/job_descriptions.py`**

Add to the imports (alongside the existing ones):

```python
from sqlalchemy import func, select

from app.core.ats_score import compute_ats_score
from app.core.storage import StorageProvider, get_storage
from app.core.tailoring import TailoringError, generate_tailored_profile
from app.models.resume_version import ResumeVersion
from app.pdf.classic_ats import TEMPLATES
```

(`select` is already imported from `sqlalchemy` — just add `func` to that existing import line rather than duplicating it.)

Add a local serializer near the top of the file, after `_get_owned_jd`:

```python
def _summarize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        "id": version.id,
        "job_description_id": version.job_description_id,
        "job_title": job_title,
        "version_number": version.version_number,
        "overall_score": version.match_result.get("overall_score"),
        "ats_score": version.ats_score.get("score"),
        "created_at": version.created_at.isoformat(),
    }


def _serialize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        **_summarize_version(version, job_title),
        "structured_profile": version.structured_profile,
        "match_result": version.match_result,
        "ats_result": version.ats_score,
    }
```

Append the route (after `match_job_description`, at the end of the file):

```python
@router.post("/{job_description_id}/tailor", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def tailor_job_description(
    request: Request,
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
    storage: StorageProvider = Depends(get_storage),
):
    jd = _get_owned_jd(db, job_description_id, current_user)

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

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

    ats_score = compute_ats_score(tailored_profile)
    match_result = compute_match(tailored_profile, jd.analysis)

    pdf_bytes = TEMPLATES["classic_ats"].render(tailored_profile)
    pdf_storage_path = storage.save(pdf_bytes, "pdf")

    # Not transactionally atomic against concurrent tailor requests for the
    # same JD (a race could produce a duplicate version_number) — acceptable
    # for this app's scale, same simple-over-locked stance the rest of the
    # codebase takes (e.g. resume upsert has no row lock either).
    existing_count = db.scalar(
        select(func.count(ResumeVersion.id)).where(
            ResumeVersion.job_description_id == jd.id, ResumeVersion.user_id == current_user.id
        )
    ) or 0

    version = ResumeVersion(
        user_id=current_user.id,
        job_description_id=jd.id,
        version_number=existing_count + 1,
        structured_profile=tailored_profile,
        ats_score=ats_score,
        match_result=match_result,
        pdf_storage_path=pdf_storage_path,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return {"data": _serialize_version(version, jd.title), "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_description_tailor_route.py -v`
Expected: PASS (7/7)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 229 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/tests/test_job_description_tailor_route.py
git commit -m "feat(backend): POST /api/job-descriptions/{id}/tailor"
```

---

### Task 6: Version read routes — JD-scoped list, global list, compare, detail

**Files:**
- Modify: `backend/app/api/job_descriptions.py`
- Create: `backend/app/api/resume_versions.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_job_description_versions_route.py`
- Test: `backend/tests/test_resume_versions_routes.py`

**Interfaces:**
- Consumes: `ResumeVersion` (Task 1).
- Produces: `GET /api/job-descriptions/{id}/versions`, `GET /api/resume-versions`, `GET /api/resume-versions/compare`, `GET /api/resume-versions/{id}` — Task 9's frontend proxies call these. `_get_owned_version` helper — Task 7 (delete) and Task 8 (pdf download) reuse it.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_versions_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="v@example.com", password_hash="x", full_name="V", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="vo@example.com", password_hash="x", full_name="VO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Role", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()
    db_session.add_all([
        ResumeVersion(user_id=user.id, job_description_id=jd.id, version_number=1, structured_profile={}, ats_score={"score": 70}, match_result={"overall_score": 60}, pdf_storage_path="a.pdf"),
        ResumeVersion(user_id=user.id, job_description_id=jd.id, version_number=2, structured_profile={}, ats_score={"score": 80}, match_result={"overall_score": 75}, pdf_storage_path="b.pdf"),
    ])
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, jd


def test_list_versions_returns_newest_first(app_client):
    client, user, other, jd = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/versions")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert [v["version_number"] for v in body] == [2, 1]
    assert body[0]["job_title"] == "Role"


def test_list_versions_404s_for_non_owner(app_client):
    client, user, other, jd = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/versions")
    assert resp.status_code == 404
```

```python
# backend/tests/test_resume_versions_routes.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.resume_versions import router as versions_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="rv@example.com", password_hash="x", full_name="RV", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="rvo@example.com", password_hash="x", full_name="RVO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd_a = JobDescription(user_id=user.id, title="Role A", source="pasted", raw_text="a")
    jd_b = JobDescription(user_id=user.id, title="Role B", source="pasted", raw_text="b")
    db_session.add_all([jd_a, jd_b])
    db_session.commit()
    v_a = ResumeVersion(user_id=user.id, job_description_id=jd_a.id, version_number=1, structured_profile={"summary": "a"}, ats_score={"score": 70, "issues": []}, match_result={"overall_score": 60, "categories": {}, "requirements": []}, pdf_storage_path="a.pdf")
    v_b = ResumeVersion(user_id=user.id, job_description_id=jd_b.id, version_number=1, structured_profile={"summary": "b"}, ats_score={"score": 90, "issues": []}, match_result={"overall_score": 85, "categories": {}, "requirements": []}, pdf_storage_path="b.pdf")
    db_session.add_all([v_a, v_b])
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, v_a, v_b


def test_list_all_versions_includes_job_title_for_each(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume-versions")
    assert resp.status_code == 200
    titles = {v["job_title"] for v in resp.json()["data"]}
    assert titles == {"Role A", "Role B"}


def test_list_all_versions_only_returns_own(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get("/api/resume-versions")
    assert resp.json()["data"] == []


def test_get_version_detail_includes_full_profile(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"] == {"summary": "a"}
    assert body["match_result"]["overall_score"] == 60


def test_get_version_detail_404s_for_non_owner(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 404


def test_compare_two_versions_returns_both(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_b.id}")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["a"]["job_title"] == "Role A"
    assert body["b"]["job_title"] == "Role B"


def test_compare_404s_if_either_version_not_owned(app_client):
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_b.id}")
    assert resp.status_code == 404


def test_compare_route_not_shadowed_by_detail_route(app_client):
    # Regression guard for the /compare vs /{version_id} declaration-order
    # gotcha: hitting /compare with valid a/b must reach the compare
    # handler, not 404 as if "compare" were treated as a version id.
    client, user, other, v_a, v_b = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_a.id}")
    assert resp.status_code == 200
    assert "a" in resp.json()["data"] and "b" in resp.json()["data"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_versions_route.py tests/test_resume_versions_routes.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.resume_versions'` and 404s on the missing `/versions` route.

- [ ] **Step 3: Add `GET /{job_description_id}/versions` to `backend/app/api/job_descriptions.py`**

Append (after `tailor_job_description`, at the end of the file):

```python
@router.get("/{job_description_id}/versions")
def list_job_description_versions(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    versions = db.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.job_description_id == jd.id, ResumeVersion.user_id == current_user.id)
        .order_by(ResumeVersion.version_number.desc())
    ).all()
    return {"data": [_summarize_version(v, jd.title) for v in versions], "error": None}
```

- [ ] **Step 4: Write `backend/app/api/resume_versions.py`**

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user
from app.database import get_db
from app.models.resume_version import ResumeVersion
from app.models.user import User

router = APIRouter()


def _summarize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        "id": version.id,
        "job_description_id": version.job_description_id,
        "job_title": job_title,
        "version_number": version.version_number,
        "overall_score": version.match_result.get("overall_score"),
        "ats_score": version.ats_score.get("score"),
        "created_at": version.created_at.isoformat(),
    }


def _serialize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        **_summarize_version(version, job_title),
        "structured_profile": version.structured_profile,
        "match_result": version.match_result,
        "ats_result": version.ats_score,
    }


def _get_owned_version(db: Session, version_id: str, user: User) -> ResumeVersion:
    version = db.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.user_id == user.id)
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume version not found")
    return version


@router.get("")
def list_resume_versions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    versions = db.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.user_id == current_user.id)
        .options(joinedload(ResumeVersion.job_description))
        .order_by(ResumeVersion.created_at.desc())
    ).all()
    return {"data": [_summarize_version(v, v.job_description.title) for v in versions], "error": None}


# NOTE: this route MUST be declared before GET /{version_id} below — FastAPI
# matches routes in declaration order, and /{version_id} is a catch-all path
# param that would otherwise swallow "/compare" as version_id="compare".
@router.get("/compare")
def compare_resume_versions(
    a: str,
    b: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    version_a = _get_owned_version(db, a, current_user)
    version_b = _get_owned_version(db, b, current_user)
    return {
        "data": {
            "a": _serialize_version(version_a, version_a.job_description.title),
            "b": _serialize_version(version_b, version_b.job_description.title),
        },
        "error": None,
    }


@router.get("/{version_id}")
def get_resume_version(
    version_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    version = _get_owned_version(db, version_id, current_user)
    return {"data": _serialize_version(version, version.job_description.title), "error": None}
```

- [ ] **Step 5: Register the router in `backend/app/main.py`**

Change the import line:

```python
from app.api import admin, auth, job_descriptions, profile, resume, resume_versions
```

Add after the existing `app.include_router(resume.router, ...)` line:

```python
app.include_router(resume_versions.router, prefix="/api/resume-versions", tags=["resume-versions"])
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_job_description_versions_route.py tests/test_resume_versions_routes.py -v`
Expected: PASS (2/2 and 7/7)

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 238 passed, 2 skipped, 0 failed.

- [ ] **Step 8: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/app/api/resume_versions.py backend/app/main.py backend/tests/test_job_description_versions_route.py backend/tests/test_resume_versions_routes.py
git commit -m "feat(backend): version read routes — JD-scoped list, global list, compare, detail"
```

---

### Task 7: `DELETE /api/resume-versions/{id}` + JD-delete PDF cascade cleanup

**Files:**
- Modify: `backend/app/api/resume_versions.py`
- Modify: `backend/app/api/job_descriptions.py`
- Test: `backend/tests/test_resume_versions_routes.py` (append)
- Test: `backend/tests/test_job_description_list_detail_delete.py` (append)

**Interfaces:**
- Consumes: `_get_owned_version` (Task 6), `StorageProvider`/`get_storage` (Spec 1).
- Produces: `DELETE /api/resume-versions/{id}` — Task 9's frontend proxy calls this.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_resume_versions_routes.py` (needs `LocalStorage`/`get_storage` wired into the fixture — replace the existing `app_client` fixture with this version that also overrides storage):

```python
from app.core.storage import LocalStorage, get_storage


@pytest.fixture()
def app_client(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="rv@example.com", password_hash="x", full_name="RV", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="rvo@example.com", password_hash="x", full_name="RVO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd_a = JobDescription(user_id=user.id, title="Role A", source="pasted", raw_text="a")
    jd_b = JobDescription(user_id=user.id, title="Role B", source="pasted", raw_text="b")
    db_session.add_all([jd_a, jd_b])
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    path_a = storage.save(b"pdf-a-bytes", "pdf")
    path_b = storage.save(b"pdf-b-bytes", "pdf")

    v_a = ResumeVersion(user_id=user.id, job_description_id=jd_a.id, version_number=1, structured_profile={"summary": "a"}, ats_score={"score": 70, "issues": []}, match_result={"overall_score": 60, "categories": {}, "requirements": []}, pdf_storage_path=path_a)
    v_b = ResumeVersion(user_id=user.id, job_description_id=jd_b.id, version_number=1, structured_profile={"summary": "b"}, ats_score={"score": 90, "issues": []}, match_result={"overall_score": 85, "categories": {}, "requirements": []}, pdf_storage_path=path_b)
    db_session.add_all([v_a, v_b])
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, v_a, v_b, storage


def test_delete_version_removes_row_and_pdf_file(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    pdf_path = v_a.pdf_storage_path
    resp = client.delete(f"/api/resume-versions/{v_a.id}", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True
    with pytest.raises(FileNotFoundError):
        storage.read(pdf_path)


def test_delete_version_404s_for_non_owner(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.delete(f"/api/resume-versions/{v_a.id}", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 404


def test_delete_version_requires_csrf(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.delete(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 403
```

**Important**: the existing fixture in this file (from Task 6) already has an `app_client` fixture without storage — the code block above **replaces it entirely** (same fixture name, extended signature/body). Also add the `LocalStorage`/`get_storage` import line near the top of the file with the other imports, and add `import pytest` if not already present at the top of the file.

Append to `backend/tests/test_job_description_list_detail_delete.py` (read this file first to match its existing fixture/import style before adding — it already has `db_session`-based user/JD setup and a `CSRF` headers constant from earlier tasks in this file):

```python
def test_delete_job_description_also_deletes_its_resume_version_pdfs(db_session, tmp_path):
    from app.core.storage import LocalStorage, get_storage
    from app.models.resume_version import ResumeVersion

    user = User(id=str(uuid.uuid4()), email="cascade-pdf@example.com", password_hash="x", full_name="X", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    pdf_path = storage.save(b"pdf-bytes", "pdf")
    db_session.add(ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path=pdf_path,
    ))
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.delete(f"/api/job-descriptions/{jd.id}", headers=CSRF)
    assert resp.status_code == 200

    with pytest.raises(FileNotFoundError):
        storage.read(pdf_path)
```

(This test defines its own local `app`/`client` rather than reusing the file's existing fixture, since it needs the storage override the existing fixture doesn't have — check the file's existing imports for `jd_router`, `FastAPI`, `TestClient`, `get_db`, `HTTPException`, `create_access_token`, `User`, `UserRole`, `JobDescription`, `uuid`, `pytest` and only add what's actually missing.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resume_versions_routes.py tests/test_job_description_list_detail_delete.py -v`
Expected: FAIL — 404 on the missing DELETE route; the cascade test fails because `delete_job_description` doesn't clean up PDFs yet.

- [ ] **Step 3: Add `DELETE /{version_id}` to `backend/app/api/resume_versions.py`**

Add to the imports:

```python
from app.core.deps import get_current_user, require_csrf_header
from app.core.storage import StorageProvider, get_storage
```

(`get_current_user` is already imported — just add `require_csrf_header` to that existing import line.)

Append the route (at the end of the file, after `get_resume_version`):

```python
@router.delete("/{version_id}", dependencies=[Depends(require_csrf_header)])
def delete_resume_version(
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    pdf_storage_path = version.pdf_storage_path
    db.delete(version)
    db.commit()
    storage.delete(pdf_storage_path)
    return {"data": {"deleted": True}, "error": None}
```

- [ ] **Step 4: Update `delete_job_description` in `backend/app/api/job_descriptions.py` to clean up cascaded PDFs**

Add to the imports (`StorageProvider`/`get_storage` — `app.core.tailoring`/`app.pdf.classic_ats` imports from Task 5 stay as-is):

```python
from app.core.storage import StorageProvider, get_storage
```

Replace the existing `delete_job_description` function:

```python
@router.delete("/{job_description_id}", dependencies=[Depends(require_csrf_header)])
def delete_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    pdf_paths = [v.pdf_storage_path for v in jd.resume_versions]
    db.delete(jd)
    db.commit()
    for path in pdf_paths:
        storage.delete(path)
    return {"data": {"deleted": True}, "error": None}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_resume_versions_routes.py tests/test_job_description_list_detail_delete.py -v`
Expected: PASS (all tests in both files)

- [ ] **Step 6: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 242 passed, 2 skipped, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add backend/app/api/resume_versions.py backend/app/api/job_descriptions.py backend/tests/test_resume_versions_routes.py backend/tests/test_job_description_list_detail_delete.py
git commit -m "feat(backend): DELETE /api/resume-versions/{id} + JD-delete PDF cascade cleanup"
```

---

### Task 8: `GET /api/resume-versions/{id}/pdf` download route

**Files:**
- Modify: `backend/app/api/resume_versions.py`
- Test: `backend/tests/test_resume_version_pdf_route.py`

**Interfaces:**
- Consumes: `_get_owned_version` (Task 6), `StorageProvider`/`get_storage` (Spec 1).
- Produces: `GET /api/resume-versions/{id}/pdf` — Task 9's frontend proxy calls this (streamed through, not parsed as JSON).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_resume_version_pdf_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.resume_versions import router as versions_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


@pytest.fixture()
def app_client(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="pdf@example.com", password_hash="x", full_name="PDF", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="pdfo@example.com", password_hash="x", full_name="PDFO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Backend Role", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    pdf_path = storage.save(b"%PDF-1.4 fake pdf bytes", "pdf")
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=3,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path=pdf_path,
    )
    db_session.add(version)
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, version


def test_download_pdf_returns_bytes_with_correct_headers(app_client):
    client, user, other, version = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 200
    assert resp.content == b"%PDF-1.4 fake pdf bytes"
    assert resp.headers["content-type"] == "application/pdf"
    assert 'attachment; filename="Backend Role_v3.pdf"' in resp.headers["content-disposition"]


def test_download_pdf_404s_for_non_owner(app_client):
    client, user, other, version = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 404


def test_download_pdf_404s_when_file_missing_from_storage(app_client):
    client, user, other, version = app_client
    # Point the row at a path that was never written, simulating storage
    # drift, without touching the filesystem directly — `_get_owned_version`'s
    # fresh query inside the route sees this session's pending state.
    version.pdf_storage_path = "does-not-exist.pdf"
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resume_version_pdf_route.py -v`
Expected: FAIL — 404 on a route that doesn't exist yet.

- [ ] **Step 3: Add the route to `backend/app/api/resume_versions.py`**

Add to the imports:

```python
from fastapi.responses import Response
```

Append the route (at the end of the file, after `delete_resume_version`):

```python
@router.get("/{version_id}/pdf")
def download_resume_version_pdf(
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    try:
        content = storage.read(version.pdf_storage_path)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The stored PDF is no longer available — try regenerating this version",
        )

    job_title = version.job_description.title
    raw_filename = f"{job_title}_v{version.version_number}.pdf"
    # Same escaping principle as resume.py's download_resume — a JD title is
    # user-supplied and never trusted verbatim in a header value.
    safe_filename = raw_filename.replace("\\", "\\\\").replace('"', '\\"')
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_resume_version_pdf_route.py -v`
Expected: PASS (3/3)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 245 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/resume_versions.py backend/tests/test_resume_version_pdf_route.py
git commit -m "feat(backend): GET /api/resume-versions/{id}/pdf"
```

---

### Task 9: Frontend — types + proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts` (append)
- Create: `frontend/src/app/api/job-descriptions/[id]/tailor/route.ts`
- Create: `frontend/src/app/api/job-descriptions/[id]/versions/route.ts`
- Create: `frontend/src/app/api/resume-versions/route.ts`
- Create: `frontend/src/app/api/resume-versions/compare/route.ts`
- Create: `frontend/src/app/api/resume-versions/[id]/route.ts`
- Create: `frontend/src/app/api/resume-versions/[id]/pdf/route.ts`

**Interfaces:**
- Consumes: `proxyToBackend`/`backendFetch` (`@/lib/api`, `@/lib/proxy`, unchanged).
- Produces: `ResumeVersionSummary`, `ResumeVersionDetail`, `VersionComparison` types in `@/lib/types` — Tasks 10-11 import these. Browser-reachable proxy routes for all of Task 5-8's backend routes.

- [ ] **Step 1: Append to `frontend/src/lib/types.ts`**

```typescript
export type ResumeVersionSummary = {
  id: string;
  job_description_id: string;
  job_title: string;
  version_number: number;
  overall_score: number;
  ats_score: number;
  created_at: string;
};

export type ResumeVersionDetail = ResumeVersionSummary & {
  structured_profile: ResumeProfile;
  match_result: MatchResult;
  ats_result: AtsScoreResult;
};

export type VersionComparison = {
  a: ResumeVersionDetail;
  b: ResumeVersionDetail;
};
```

- [ ] **Step 2: Write `frontend/src/app/api/job-descriptions/[id]/tailor/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/job-descriptions/${id}/tailor`, request, { csrf: true });
}
```

- [ ] **Step 3: Write `frontend/src/app/api/job-descriptions/[id]/versions/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/job-descriptions/${id}/versions`, request);
}
```

- [ ] **Step 4: Write `frontend/src/app/api/resume-versions/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/resume-versions", request);
}
```

- [ ] **Step 5: Write `frontend/src/app/api/resume-versions/compare/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search; // includes leading "?a=...&b=..."
  return proxyToBackend(`/api/resume-versions/compare${query}`, request);
}
```

- [ ] **Step 6: Write `frontend/src/app/api/resume-versions/[id]/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/resume-versions/${id}`, request);
}

export async function DELETE(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/resume-versions/${id}`, request, { csrf: true });
}
```

- [ ] **Step 7: Write `frontend/src/app/api/resume-versions/[id]/pdf/route.ts`**

This one streams binary content through — `proxyToBackend` always sets `Content-Type: application/json` and reads the backend response as text, which would corrupt PDF bytes. Call `backendFetch` directly instead and relay the binary body and headers unchanged:

```typescript
import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const backendRes = await backendFetch(`/api/resume-versions/${id}/pdf`, { method: "GET" });

  if (!backendRes.ok) {
    const body = await backendRes.text();
    return new NextResponse(body, {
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

- [ ] **Step 8: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean. If `tsc --noEmit` fails on a missing global type (`LayoutProps`/`PageProps`) in a file you didn't touch, that means `.next/types` hasn't been generated yet in this checkout — run `npm run build` first (generates it) and re-run `tsc --noEmit`. Do not edit `layout.tsx` or any file outside the ones this task names to work around it.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/lib/types.ts "frontend/src/app/api/job-descriptions/[id]/tailor" "frontend/src/app/api/job-descriptions/[id]/versions" frontend/src/app/api/resume-versions
git commit -m "feat(frontend): tailoring/versioning types + proxy routes"
```

---

### Task 10: Frontend — `TailoredVersionsPanel`, wired into the JD detail page

**Files:**
- Create: `frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx`
- Modify: `frontend/src/app/(app)/job-descriptions/[id]/page.tsx`

**Interfaces:**
- Consumes: `POST /api/job-descriptions/[id]/tailor`, `GET /api/job-descriptions/[id]/versions`, `DELETE /api/resume-versions/[id]` (Task 9), `ResumeVersionSummary` type (Task 9), `@/components/ui/button` (Phase 1).
- Produces: `TailoredVersionsPanel` component rendered on the JD detail page.

- [ ] **Step 1: Write `frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx`**

```tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { ResumeVersionSummary } from "@/lib/types";

export function TailoredVersionsPanel({
  jobDescriptionId,
  initialVersions,
  hasResume,
}: {
  jobDescriptionId: string;
  initialVersions: ResumeVersionSummary[];
  hasResume: boolean;
}) {
  const [versions, setVersions] = useState<ResumeVersionSummary[]>(initialVersions);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);

  async function tailor() {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/job-descriptions/${jobDescriptionId}/tailor`, { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't tailor this resume");
        return;
      }
      const body = await res.json();
      setVersions((prev) => [body.data, ...prev]);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setLoading(false);
    }
  }

  async function deleteVersion(id: string) {
    setDeletingId(id);
    try {
      const res = await fetch(`/api/resume-versions/${id}`, { method: "DELETE" });
      if (res.ok) {
        setVersions((prev) => prev.filter((v) => v.id !== id));
        setSelected((prev) => prev.filter((s) => s !== id));
      }
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setDeletingId(null);
    }
  }

  function toggleSelected(id: string) {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((s) => s !== id);
      if (prev.length >= 2) return [prev[1], id];
      return [...prev, id];
    });
  }

  return (
    <div className="mt-8 flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-lg font-semibold">Tailored Resumes</h2>
        <div className="flex items-center gap-2">
          {selected.length === 2 && (
            <Button variant="ghost" size="sm" asChild>
              <a href={`/resume-versions/compare?a=${selected[0]}&b=${selected[1]}`}>Compare Selected</a>
            </Button>
          )}
          <Button size="sm" onClick={tailor} disabled={loading || !hasResume}>
            {loading ? "Tailoring..." : versions.length > 0 ? "Regenerate" : "Tailor Resume"}
          </Button>
        </div>
      </div>

      {!hasResume && <p className="text-sm text-muted-foreground">Upload a resume first to tailor it for this job.</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}

      {versions.length > 0 && (
        <ul className="flex flex-col gap-2">
          {versions.map((version) => (
            <li
              key={version.id}
              className="flex items-center justify-between gap-4 rounded-lg border border-border/60 px-4 py-2.5"
            >
              <label className="flex items-center gap-2.5 text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(version.id)}
                  onChange={() => toggleSelected(version.id)}
                  aria-label={`Select v${version.version_number} for comparison`}
                />
                <span className="font-medium">v{version.version_number}</span>
                <span className="text-muted-foreground">{version.overall_score}% match</span>
                <span className="text-muted-foreground">ATS {version.ats_score}/100</span>
              </label>
              <div className="flex items-center gap-2">
                <Button variant="ghost" size="sm" asChild>
                  <a href={`/api/resume-versions/${version.id}/pdf`}>Download PDF</a>
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteVersion(version.id)}
                  disabled={deletingId === version.id}
                >
                  {deletingId === version.id ? "Deleting..." : "Delete"}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Modify `frontend/src/app/(app)/job-descriptions/[id]/page.tsx`**

Replace the whole file:

```tsx
import { notFound } from "next/navigation";

import { DeleteJobDescriptionButton } from "@/components/job-descriptions/DeleteJobDescriptionButton";
import { MatchPanel } from "@/components/job-descriptions/MatchPanel";
import { TailoredVersionsPanel } from "@/components/job-descriptions/TailoredVersionsPanel";
import { serverGet } from "@/lib/api";
import type { JobDescription, Resume, ResumeVersionSummary } from "@/lib/types";

export default async function JobDescriptionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobDescription>(`/api/job-descriptions/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const jd = body.data;
  const { body: resumeBody } = await serverGet<Resume>("/api/resume");
  const { body: versionsBody } = await serverGet<ResumeVersionSummary[]>(`/api/job-descriptions/${id}/versions`);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{jd.title}</h1>
          <p className="text-sm text-muted-foreground">
            {jd.source === "url" ? `From ${jd.source_url}` : "Pasted"} — saved{" "}
            {new Date(jd.created_at).toLocaleDateString()}
          </p>
        </div>
        <DeleteJobDescriptionButton id={jd.id} />
      </div>
      <pre className="whitespace-pre-wrap rounded-lg border border-border/60 p-6 text-sm">{jd.raw_text}</pre>
      <MatchPanel jobDescriptionId={jd.id} initiallyAnalyzed={jd.analyzed_at !== null} hasResume={resumeBody.data !== null} />
      <TailoredVersionsPanel
        jobDescriptionId={jd.id}
        initialVersions={versionsBody.data ?? []}
        hasResume={resumeBody.data !== null}
      />
    </main>
  );
}
```

- [ ] **Step 3: Run `npx tsc --noEmit`, `npm run lint`, and `npm run build`**

All three must be clean/succeed. Touch only the two files this task names — see Task 9 Step 8's note on the `.next/types` gotcha if `tsc` fails on a global type in an untouched file.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx "frontend/src/app/(app)/job-descriptions/[id]/page.tsx"
git commit -m "feat(frontend): TailoredVersionsPanel wired into the JD detail page"
```

---

### Task 11: Frontend — global "Resume Tailor" list page + Compare view

**Files:**
- Create: `frontend/src/app/(app)/tailor/page.tsx`
- Create: `frontend/src/app/(app)/resume-versions/compare/page.tsx`
- Modify: `frontend/src/components/layout/Sidebar.tsx`

**Interfaces:**
- Consumes: `GET /api/resume-versions`, `GET /api/resume-versions/compare` (Task 9), `ResumeVersionSummary`/`VersionComparison` types (Task 9), `serverGet` (`@/lib/api`, unchanged).
- Produces: `/tailor` page (enabled sidebar nav item), `/resume-versions/compare` page.

- [ ] **Step 1: Enable the sidebar nav item in `frontend/src/components/layout/Sidebar.tsx`**

Change this line in `NAV_ITEMS`:

```typescript
  { label: "Resume Tailor", href: "/tailor", enabled: false, icon: Wand2 },
```

to:

```typescript
  { label: "Resume Tailor", href: "/tailor", enabled: true, icon: Wand2 },
```

- [ ] **Step 2: Write `frontend/src/app/(app)/tailor/page.tsx`**

```tsx
import Link from "next/link";

import { serverGet } from "@/lib/api";
import type { ResumeVersionSummary } from "@/lib/types";

export default async function TailorPage() {
  const { body } = await serverGet<ResumeVersionSummary[]>("/api/resume-versions");
  const versions = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Resume Tailor</h1>

      {versions.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Tailor a resume from any job description&apos;s page to see it here.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {versions.map((version) => (
            <li
              key={version.id}
              className="flex items-center justify-between gap-4 rounded-lg border border-border/60 px-4 py-3"
            >
              <div>
                <Link href={`/job-descriptions/${version.job_description_id}`} className="font-medium hover:underline">
                  {version.job_title}
                </Link>
                <p className="text-xs text-muted-foreground">
                  v{version.version_number} — {new Date(version.created_at).toLocaleDateString()}
                </p>
              </div>
              <div className="flex items-center gap-4 text-sm text-muted-foreground">
                <span>{version.overall_score}% match</span>
                <span>ATS {version.ats_score}/100</span>
                <a href={`/api/resume-versions/${version.id}/pdf`} className="text-primary hover:underline">
                  Download PDF
                </a>
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
```

- [ ] **Step 3: Write `frontend/src/app/(app)/resume-versions/compare/page.tsx`**

```tsx
import { notFound } from "next/navigation";

import { serverGet } from "@/lib/api";
import type { VersionComparison } from "@/lib/types";

function ScoreCard({ label, version }: { label: string; version: VersionComparison["a"] }) {
  return (
    <div className="flex flex-1 flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div>
        <p className="text-xs font-medium uppercase text-muted-foreground">{label}</p>
        <p className="text-lg font-semibold">
          {version.job_title} — v{version.version_number}
        </p>
      </div>
      <div>
        <p className="text-3xl font-semibold">{version.overall_score}% Match</p>
        <p className="text-sm text-muted-foreground">ATS Score: {version.ats_result.score}/100</p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(version.match_result.categories).map(([key, value]) => (
          <div key={key} className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{key}</span>
            <span className="text-sm font-medium">{value}%</span>
          </div>
        ))}
      </div>
      {version.ats_result.issues.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase text-muted-foreground">ATS Issues</span>
          <ul className="flex flex-col gap-1">
            {version.ats_result.issues.map((issue) => (
              <li key={issue.check} className="text-sm text-amber-600 dark:text-amber-400">
                {issue.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default async function CompareVersionsPage({
  searchParams,
}: {
  searchParams: Promise<{ a?: string; b?: string }>;
}) {
  const { a, b } = await searchParams;
  if (!a || !b) {
    notFound();
  }

  const { status, body } = await serverGet<VersionComparison>(`/api/resume-versions/compare?a=${a}&b=${b}`);
  if (status === 404 || !body.data) {
    notFound();
  }

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Compare Versions</h1>
      <div className="flex flex-col gap-6 sm:flex-row">
        <ScoreCard label="Version A" version={body.data.a} />
        <ScoreCard label="Version B" version={body.data.b} />
      </div>
    </main>
  );
}
```

- [ ] **Step 4: Run `npx tsc --noEmit`, `npm run lint`, and `npm run build`**

All three must be clean/succeed. Touch only the three files this task names.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/layout/Sidebar.tsx "frontend/src/app/(app)/tailor" "frontend/src/app/(app)/resume-versions"
git commit -m "feat(frontend): global Resume Tailor page + version compare view"
```

---

## Final Verification

- [ ] **Backend:** from `backend/`, run `pytest -v` — expect 245 passed, 2 skipped, 0 failed (the two skips are the no-API-key LLM tests from Spec 2/3; if a real key is present, both should PASS instead of skip — either outcome is fine, a FAIL is not).
- [ ] **Frontend:** from `frontend/`, run `npm run test` — expect the pre-existing 27 tests still passing (this spec adds no new frontend unit tests — `TailoredVersionsPanel`/compare/list pages are exercised manually, same reasoning Specs 2-3 gave for their own thin frontend surfaces; all the real logic this spec adds lives in `tailoring.py`/`app/pdf/`, which get full backend unit coverage instead).
- [ ] **Frontend build:** from `frontend/`, run `npm run build` — expect a successful production build with no type errors.
- [ ] **End-to-end manual walkthrough (optional but recommended before merge):** with both servers running, in a browser: log in → ensure a resume is uploaded → visit a saved job description → click "Tailor Resume" → confirm a new version appears with a score and ATS score → click "Download PDF" and confirm it opens as a real, readable PDF with the tailored content → click "Regenerate" and confirm v2 appears → select two versions and click "Compare Selected" → confirm the compare page shows both side by side → delete a version and confirm it disappears from both the JD page and the global `/tailor` page → delete the whole job description and confirm no orphaned PDF files remain in `backend/uploads/`.
