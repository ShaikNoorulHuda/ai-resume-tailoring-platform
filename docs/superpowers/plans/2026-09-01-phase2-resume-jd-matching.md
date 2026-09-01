# Phase 2 Spec 3: Resume-JD Matching + ATS Scoring — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Analyze a saved job description into structured requirements via
the LLM (cached), then compute a resume-vs-JD match score and a standalone
resume ATS score entirely in Python — no LLM cost for either scoring step.

**Architecture:** FastAPI backend adds two pure-function modules
(`matching.py`, `ats_score.py`, zero DB/FastAPI imports, fully unit-
testable) plus one LLM-touching module (`jd_analysis.py`), three new
routes, and two DB columns. Next.js frontend adds three proxy routes and
two presentational panels wired into the existing JD detail and resume
pages from Specs 1/2 — no new pages, no new nav entries.

**Tech Stack:** Same as Specs 1/2 — FastAPI/SQLAlchemy/Alembic backend,
Next.js/React/TypeScript frontend, `anthropic` SDK via the existing
`LLMProvider` abstraction.

## Global Constraints

- Response envelope: `{"data": ..., "error": ...}`; error paths
  `raise HTTPException(...)`, never a hand-rolled envelope.
- Every route derives rows from `current_user.id`, filtered directly in
  the query — never a bare id lookup followed by a separate ownership
  check.
- CSRF (`X-Requested-With: career-intel-frontend`) required on the one
  mutating route this spec adds (`POST /analyze`); the two `GET` routes
  correctly omit it.
- `matching.py` and `ats_score.py` take zero FastAPI/SQLAlchemy imports —
  pure functions of plain dicts, so every case is a direct unit test, no
  mocking, no DB fixture.
- Category weights in `matching.py` are module-level constants that must
  sum to exactly `1.0` — guarded by a test.
- The LLM analysis result is cached on the `JobDescription` row
  (`analysis`/`analyzed_at` columns) and never silently re-run — only an
  explicit `?force=true` re-runs it. JD text is immutable (no edit route),
  so a cached analysis never goes stale on its own.
- `LLMProvider.complete()` (Spec 2) is the only LLM entry point — no new
  provider classes, no structured/JSON-mode SDK features.
- Postgres-portable schema: new columns use `JSON`/`DateTime`, no native
  `ARRAY`/`JSONB`.
- Anti-hallucination discipline for JD analysis: the LLM must only extract
  what the JD text actually states — empty list, not invented content,
  when a category isn't present (mirrors Spec 1's resume-parser
  discipline).

---

## Task List Overview

1. `JobDescription.analysis`/`analyzed_at` columns + migration + `_serialize` update
2. `jd_analysis.py` — LLM-backed JD text → structured analysis
3. `POST /api/job-descriptions/{id}/analyze` route
4. `matching.py` part 1 — normalization + skills/technology scoring
5. `matching.py` part 2 — experience/education/prose scoring + `compute_match`
6. `ats_score.py` — standalone resume ATS score
7. `GET /api/job-descriptions/{id}/match` route
8. `GET /api/resume/ats-score` route
9. Frontend: types + 3 proxy routes
10. Frontend: `MatchPanel` component, wired into the JD detail page
11. Frontend: `AtsScorePanel` component, wired into the resume page

---

### Task 1: `JobDescription.analysis`/`analyzed_at` columns + migration + `_serialize`

**Files:**
- Modify: `backend/app/models/job_description.py`
- Modify: `backend/app/api/job_descriptions.py` (`_serialize` only)
- Create: `backend/migrations/versions/0004_job_description_analysis.py`
- Test: `backend/tests/test_job_description_analysis_field.py`

**Interfaces:**
- Consumes: `JobDescription` model, `_summarize`/`_serialize` (Spec 2, same files).
- Produces: `JobDescription.analysis: dict | None`, `.analyzed_at: datetime | None` — Tasks 2, 3, 7 read/write these.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_job_description_analysis_field.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User, UserRole


@pytest.fixture()
def client(db_session):
    user = User(
        id=str(uuid.uuid4()), email="analysis-field@example.com", password_hash="x",
        full_name="Field Tester", role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user, db_session


def test_detail_response_includes_null_analysis_before_analyzing(client):
    test_client, user, db_session = client
    jd = JobDescription(user_id=user.id, title="Test JD", source="pasted", raw_text="some text")
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get(f"/api/job-descriptions/{jd.id}")
    body = resp.json()["data"]
    assert body["analysis"] is None
    assert body["analyzed_at"] is None


def test_detail_response_includes_analysis_once_set(client):
    test_client, user, db_session = client
    from app.core.timeutil import utcnow

    jd = JobDescription(
        user_id=user.id, title="Test JD", source="pasted", raw_text="some text",
        analysis={"required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
                  "qualifications": [], "experience_requirements": [], "education_requirements": [],
                  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []},
        analyzed_at=utcnow(),
    )
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get(f"/api/job-descriptions/{jd.id}")
    body = resp.json()["data"]
    assert body["analysis"]["required_skills"] == ["Python"]
    assert body["analyzed_at"] is not None


def test_list_response_still_omits_analysis(client):
    test_client, user, db_session = client
    jd = JobDescription(user_id=user.id, title="Test JD", source="pasted", raw_text="some text")
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get("/api/job-descriptions")
    body = resp.json()["data"][0]
    assert "analysis" not in body
    assert "analyzed_at" not in body
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_analysis_field.py -v`
Expected: FAIL — `JobDescription` has no `analysis`/`analyzed_at` attributes.

- [ ] **Step 3: Add the columns to `backend/app/models/job_description.py`**

Add to the imports line (currently `from sqlalchemy import DateTime, ForeignKey, String, Text`):

```python
from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
```

Add these two lines to the `JobDescription` class, after `raw_text`:

```python
    analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

- [ ] **Step 4: Update `_serialize` in `backend/app/api/job_descriptions.py`**

Replace:

```python
def _serialize(jd: JobDescription) -> dict:
    return {**_summarize(jd), "source_url": jd.source_url, "raw_text": jd.raw_text}
```

with:

```python
def _serialize(jd: JobDescription) -> dict:
    return {
        **_summarize(jd),
        "source_url": jd.source_url,
        "raw_text": jd.raw_text,
        "analysis": jd.analysis,
        "analyzed_at": jd.analyzed_at.isoformat() if jd.analyzed_at else None,
    }
```

`_summarize` (used by the list route) is untouched — analysis stays out of
the list payload, same "summary vs. detail" split Spec 2 established.

- [ ] **Step 5: Create the migration**

```python
# backend/migrations/versions/0004_job_description_analysis.py
"""add job_description analysis columns

Revision ID: 3f91c2a8d4e7
Revises: 2a70ddeb3f6b
Create Date: 2026-09-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3f91c2a8d4e7'
down_revision: Union[str, None] = '2a70ddeb3f6b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('job_descriptions', sa.Column('analysis', sa.JSON(), nullable=True))
    op.add_column('job_descriptions', sa.Column('analyzed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('job_descriptions', 'analyzed_at')
    op.drop_column('job_descriptions', 'analysis')
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_job_description_analysis_field.py -v`
Expected: PASS (3/3).

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 147 passed, 1 skipped, 0 failed (144 existing + 3 new).

- [ ] **Step 8: Commit**

```bash
git add backend/app/models/job_description.py backend/app/api/job_descriptions.py backend/migrations/versions/0004_job_description_analysis.py backend/tests/test_job_description_analysis_field.py
git commit -m "feat(backend): add analysis/analyzed_at columns to JobDescription"
```

---

### Task 2: `jd_analysis.py` — LLM-backed JD text → structured analysis

**Files:**
- Create: `backend/app/core/jd_analysis.py`
- Test: `backend/tests/test_jd_analysis.py`

**Interfaces:**
- Consumes: `LLMProvider` (Spec 2, `app.core.llm_provider`).
- Produces: `JdAnalysisError` (exception), `async def analyze_job_description(llm: LLMProvider, raw_text: str) -> dict` — Task 3 calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_jd_analysis.py
import pytest

from app.config import settings
from app.core.jd_analysis import JD_ANALYSIS_KEYS, JdAnalysisError, analyze_job_description
from app.core.llm_provider import AnthropicProvider, LLMProvider


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str):
        self._response = response

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        return self._response


VALID_JSON = """{
  "required_skills": ["Python", "FastAPI"],
  "preferred_skills": ["Docker"],
  "responsibilities": ["Build APIs"],
  "qualifications": ["3+ years experience"],
  "experience_requirements": ["3+ years"],
  "education_requirements": ["Bachelor's degree"],
  "technologies": ["PostgreSQL"],
  "certifications": [],
  "keywords": ["backend", "API"],
  "soft_skills": ["communication"]
}"""


@pytest.mark.asyncio
async def test_parses_valid_json_response():
    result = await analyze_job_description(FakeLLMProvider(VALID_JSON), "some JD text")
    assert result["required_skills"] == ["Python", "FastAPI"]
    assert set(result.keys()) == set(JD_ANALYSIS_KEYS)


@pytest.mark.asyncio
async def test_strips_markdown_code_fence():
    fenced = f"```json\n{VALID_JSON}\n```"
    result = await analyze_job_description(FakeLLMProvider(fenced), "some JD text")
    assert result["required_skills"] == ["Python", "FastAPI"]


@pytest.mark.asyncio
async def test_raises_on_malformed_json():
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider("not json at all"), "some JD text")


@pytest.mark.asyncio
async def test_raises_when_response_is_a_json_array_not_object():
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider("[1, 2, 3]"), "some JD text")


@pytest.mark.asyncio
async def test_missing_field_defaults_to_empty_list_when_all_others_present():
    # every key except one present, that one omitted entirely
    import json

    payload = json.loads(VALID_JSON)
    del payload["certifications"]
    result = await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")
    assert result["certifications"] == []


@pytest.mark.asyncio
async def test_raises_when_field_is_not_a_list():
    import json

    payload = json.loads(VALID_JSON)
    payload["required_skills"] = "Python"
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")


@pytest.mark.asyncio
async def test_raises_when_list_contains_non_string():
    import json

    payload = json.loads(VALID_JSON)
    payload["required_skills"] = ["Python", 5]
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")


@pytest.mark.skipif(not settings.ANTHROPIC_API_KEY, reason="ANTHROPIC_API_KEY not set — skipping live API test")
@pytest.mark.asyncio
async def test_real_llm_analyzes_a_trivial_job_description():
    provider = AnthropicProvider(api_key=settings.ANTHROPIC_API_KEY, model=settings.ANTHROPIC_MODEL)
    result = await analyze_job_description(
        provider,
        "We are hiring a Senior Python Developer. Requirements: 5+ years of Python experience, "
        "familiarity with FastAPI and PostgreSQL. Bachelor's degree in Computer Science preferred.",
    )
    assert set(result.keys()) == set(JD_ANALYSIS_KEYS)
    assert any("python" in s.lower() for s in result["required_skills"] + result["technologies"])
```

Note: a missing key defaults cleanly to `[]` (Step 3's implementation
never raises for an absent key, only for a key present with the wrong
type) — `test_missing_field_defaults_to_empty_list_when_all_others_present`
covers that. There is deliberately no "raises when a field is missing"
test, since that would contradict the designed default-to-`[]` behavior —
a real LLM response omitting one empty category (rather than writing `[]`
explicitly) is a plausible, harmless variation the parser should tolerate,
not an error.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jd_analysis.py -v`
Expected: FAIL — `app.core.jd_analysis` doesn't exist yet.

- [ ] **Step 3: Write `backend/app/core/jd_analysis.py`**

```python
import json

from app.core.llm_provider import LLMProvider

JD_ANALYSIS_KEYS = [
    "required_skills",
    "preferred_skills",
    "responsibilities",
    "qualifications",
    "experience_requirements",
    "education_requirements",
    "technologies",
    "certifications",
    "keywords",
    "soft_skills",
]

SYSTEM_PROMPT = """You are a job description analyzer. Extract structured information from the job description text the user provides.

Return ONLY a JSON object with exactly these keys, each a list of strings (use an empty list if that category isn't mentioned in the text):
required_skills, preferred_skills, responsibilities, qualifications, experience_requirements, education_requirements, technologies, certifications, keywords, soft_skills

Only include what the job description text actually states. Do not invent or infer content that isn't there. Do not include any text outside the JSON object — no markdown code fences, no explanation, just the raw JSON object."""


class JdAnalysisError(Exception):
    """Raised when the LLM response can't be parsed into a valid analysis."""


async def analyze_job_description(llm: LLMProvider, raw_text: str) -> dict:
    response = await llm.complete(system=SYSTEM_PROMPT, user=raw_text, max_tokens=2048)
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise JdAnalysisError(f"LLM response was not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise JdAnalysisError("LLM response was not a JSON object")

    result: dict = {}
    for key in JD_ANALYSIS_KEYS:
        value = parsed.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise JdAnalysisError(f"Field '{key}' must be a list of strings")
        result[key] = value
    return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jd_analysis.py -v`
Expected: 7 passed, 1 skipped (`test_real_llm_analyzes_a_trivial_job_description`
skips cleanly without a key).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 154 passed, 2 skipped, 0 failed (147 + 7 new passing; the LLM
integration test adds a second skip alongside Spec 2's).

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/jd_analysis.py backend/tests/test_jd_analysis.py
git commit -m "feat(backend): jd_analysis module — LLM-backed JD structured extraction"
```

---

### Task 3: `POST /api/job-descriptions/{id}/analyze` route

**Files:**
- Modify: `backend/app/api/job_descriptions.py`
- Test: `backend/tests/test_job_description_analyze_route.py`

**Interfaces:**
- Consumes: `analyze_job_description`, `JdAnalysisError` (Task 2), `get_llm_provider` (Spec 2), `JobDescription.analysis`/`.analyzed_at` (Task 1).
- Produces: `POST /api/job-descriptions/{id}/analyze` — Task 10's frontend calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_analyze_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": [], "experience_requirements": [], "education_requirements": [],
  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []
}"""


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_ANALYSIS_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    jd = JobDescription(user_id=user_a.id, title="A's JD", source="pasted", raw_text="some job text")
    db_session.add(jd)
    db_session.commit()

    fake_llm = FakeLLMProvider()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user_a, user_b, jd, fake_llm, db_session


def test_analyze_calls_llm_and_stores_result(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["required_skills"] == ["Python"]
    assert fake_llm.call_count == 1

    db_session.refresh(jd)
    assert jd.analysis["required_skills"] == ["Python"]
    assert jd.analyzed_at is not None


def test_analyze_second_call_uses_cache_not_llm(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 1  # not called again


def test_analyze_with_force_reruns_llm(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze?force=true", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 2


def test_analyze_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 404


def test_analyze_404s_for_nonexistent_id(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{uuid.uuid4()}/analyze", headers=CSRF)
    assert resp.status_code == 404


def test_analyze_requires_csrf(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze")
    assert resp.status_code == 403


def test_analyze_returns_502_on_malformed_llm_response(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    fake_llm.response = "not valid json"
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 502

    db_session.refresh(jd)
    assert jd.analysis is None  # nothing stored on failure
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_analyze_route.py -v`
Expected: FAIL — 404s on the route, which doesn't exist yet.

- [ ] **Step 3: Add the route to `backend/app/api/job_descriptions.py`**

Add to the imports:

```python
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.timeutil import utcnow
```

Append the route (after `delete_job_description`, at the end of the file):

```python
@router.post("/{job_description_id}/analyze", dependencies=[Depends(require_csrf_header)])
async def analyze_job_description_route(
    job_description_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")

    if jd.analysis is not None and not force:
        return {"data": jd.analysis, "error": None}

    try:
        analysis = await analyze_job_description(llm, jd.raw_text)
    except JdAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jd.analysis = analysis
    jd.analyzed_at = utcnow()
    db.commit()
    return {"data": analysis, "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_description_analyze_route.py -v`
Expected: PASS (7/7).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 161 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/tests/test_job_description_analyze_route.py
git commit -m "feat(backend): POST /api/job-descriptions/{id}/analyze"
```

---

### Task 4: `matching.py` part 1 — normalization + skills/technology scoring

**Files:**
- Create: `backend/app/core/matching.py`
- Test: `backend/tests/test_matching.py`

**Interfaces:**
- Consumes: nothing (pure Python).
- Produces: `_normalize(s: str) -> str`, `_tokens(s: str) -> set[str]`, `_status(jd_term: str, resume_terms: set[str]) -> str`, `_score_terms(jd_terms: list[str], resume_terms: set[str], weight_map: dict[str, float] | None, category: str) -> tuple[float, list[dict]]` — Task 5 imports and extends this same module.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_matching.py
from app.core.matching import _normalize, _score_terms, _status, _tokens


def test_normalize_expands_known_synonym():
    assert _normalize("JS") == "javascript"
    assert _normalize("  Python  ") == "python"


def test_normalize_leaves_unknown_term_lowercased():
    assert _normalize("Rust") == "rust"


def test_tokens_splits_on_non_alphanumeric():
    assert _tokens("AWS Lambda") == {"aws", "lambda"}


def test_status_strong_on_exact_normalized_match():
    assert _status("Python", {"python", "docker"}) == "strong"


def test_status_strong_on_synonym_match():
    assert _status("JS", {"javascript"}) == "strong"


def test_status_weak_on_partial_token_overlap():
    assert _status("AWS Lambda", {"aws"}) == "weak"


def test_status_missing_when_no_overlap():
    assert _status("Kubernetes", {"python", "docker"}) == "missing"


def test_score_terms_empty_jd_list_scores_100():
    score, reqs = _score_terms([], {"python"}, None, category="skills")
    assert score == 100.0
    assert reqs == []


def test_score_terms_all_strong_matches_scores_100():
    score, reqs = _score_terms(["Python", "Docker"], {"python", "docker"}, None, category="skills")
    assert score == 100.0
    assert all(r["status"] == "strong" for r in reqs)
    assert all(r["category"] == "skills" for r in reqs)


def test_score_terms_all_missing_scores_0():
    score, reqs = _score_terms(["Kubernetes"], {"python"}, None, category="technology")
    assert score == 0.0
    assert reqs[0]["status"] == "missing"


def test_score_terms_weak_match_counts_half():
    score, reqs = _score_terms(["AWS Lambda"], {"aws"}, None, category="technology")
    assert score == 50.0
    assert reqs[0]["status"] == "weak"


def test_score_terms_applies_weight_map():
    # "Python" weighted 2x, "Docker" weighted 1x; only Python matches
    weight_map = {"Python": 2.0, "Docker": 1.0}
    score, reqs = _score_terms(["Python", "Docker"], {"python"}, weight_map, category="skills")
    assert score == round(2.0 / 3.0 * 100, 10)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_matching.py -v`
Expected: FAIL — `app.core.matching` doesn't exist yet.

- [ ] **Step 3: Write `backend/app/core/matching.py`**

```python
import re

SYNONYMS = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "k8s": "kubernetes",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "db": "database",
    "aws": "amazon web services",
    "gcp": "google cloud platform",
    "nlp": "natural language processing",
    "oop": "object oriented programming",
    "api": "application programming interface",
    "ui": "user interface",
    "ux": "user experience",
    "sql": "structured query language",
    "nosql": "non relational database",
    "vm": "virtual machine",
    "cv": "computer vision",
    "llm": "large language model",
}


def _normalize(s: str) -> str:
    cleaned = s.strip().lower()
    return SYNONYMS.get(cleaned, cleaned)


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def _status(jd_term: str, resume_terms: set[str]) -> str:
    norm = _normalize(jd_term)
    if norm in resume_terms:
        return "strong"
    jd_tokens = _tokens(norm)
    for resume_term in resume_terms:
        if norm in resume_term or resume_term in norm:
            return "weak"
        if jd_tokens & _tokens(resume_term):
            return "weak"
    return "missing"


def _score_terms(
    jd_terms: list[str],
    resume_terms: set[str],
    weight_map: dict[str, float] | None,
    category: str,
) -> tuple[float, list[dict]]:
    if not jd_terms:
        return 100.0, []

    total_weight = 0.0
    matched_weight = 0.0
    requirements = []
    for term in jd_terms:
        weight = (weight_map or {}).get(term, 1.0)
        total_weight += weight
        status = _status(term, resume_terms)
        if status == "strong":
            matched_weight += weight
        elif status == "weak":
            matched_weight += weight * 0.5
        requirements.append({"text": term, "category": category, "status": status})

    score = (matched_weight / total_weight) * 100 if total_weight else 100.0
    return round(score, 10), requirements
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_matching.py -v`
Expected: PASS (12/12).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 173 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/matching.py backend/tests/test_matching.py
git commit -m "feat(backend): matching.py part 1 — normalization + term scoring"
```

---

### Task 5: `matching.py` part 2 — experience/education/prose scoring + `compute_match`

**Files:**
- Modify: `backend/app/core/matching.py` (append)
- Modify: `backend/tests/test_matching.py` (append)

**Interfaces:**
- Consumes: `_normalize`, `_tokens`, `_status`, `_score_terms` (Task 4, same module).
- Produces: `WEIGHTS: dict[str, float]`, `def compute_match(resume_profile: dict, jd_analysis: dict) -> dict` — Task 7's route calls this.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_matching.py`:

```python
from app.core.matching import WEIGHTS, compute_match


def test_weights_sum_to_one():
    assert round(sum(WEIGHTS.values()), 10) == 1.0


EMPTY_RESUME = {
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

EMPTY_JD_ANALYSIS = {
    "required_skills": [], "preferred_skills": [], "responsibilities": [], "qualifications": [],
    "experience_requirements": [], "education_requirements": [], "technologies": [],
    "certifications": [], "keywords": [], "soft_skills": [],
}


def test_compute_match_empty_jd_analysis_scores_100_everywhere():
    result = compute_match(EMPTY_RESUME, EMPTY_JD_ANALYSIS)
    assert result["overall_score"] == 100
    assert all(v == 100 for v in result["categories"].values())
    assert result["requirements"] == []


def test_compute_match_experience_strong_when_resume_exceeds_requirement():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2015", "end_date": "2023", "description": None}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["5+ years"]}
    result = compute_match(resume, jd)
    assert result["categories"]["experience"] == 100
    exp_reqs = [r for r in result["requirements"] if r["category"] == "experience"]
    assert exp_reqs[0]["status"] == "strong"


def test_compute_match_experience_missing_when_resume_far_short():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2022", "end_date": "2023", "description": None}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["10+ years"]}
    result = compute_match(resume, jd)
    exp_reqs = [r for r in result["requirements"] if r["category"] == "experience"]
    assert exp_reqs[0]["status"] == "missing"


def test_compute_match_experience_requirement_with_no_number_is_skipped():
    resume = {**EMPTY_RESUME, "experience": []}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["Some relevant experience"]}
    result = compute_match(resume, jd)
    assert result["categories"]["experience"] == 100  # unscoreable requirement doesn't count against it
    assert not [r for r in result["requirements"] if r["category"] == "experience"]


def test_compute_match_education_strong_when_resume_meets_level():
    resume = {**EMPTY_RESUME, "education": [{"degree": "Master of Science", "institution": "X", "start_date": None, "end_date": None}]}
    jd = {**EMPTY_JD_ANALYSIS, "education_requirements": ["Bachelor's degree required"]}
    result = compute_match(resume, jd)
    assert result["categories"]["education"] == 100
    edu_reqs = [r for r in result["requirements"] if r["category"] == "education"]
    assert edu_reqs[0]["status"] == "strong"


def test_compute_match_education_missing_when_resume_below_level():
    resume = {**EMPTY_RESUME, "education": [{"degree": "Associate Degree", "institution": "X", "start_date": None, "end_date": None}]}
    jd = {**EMPTY_JD_ANALYSIS, "education_requirements": ["PhD required"]}
    result = compute_match(resume, jd)
    edu_reqs = [r for r in result["requirements"] if r["category"] == "education"]
    assert edu_reqs[0]["status"] == "missing"


def test_compute_match_responsibilities_scored_via_prose_overlap():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": None, "end_date": None,
         "description": "Led cross functional teams to build scalable backend systems"}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "responsibilities": ["Lead cross functional teams"]}
    result = compute_match(resume, jd)
    assert result["categories"]["responsibilities"] == 100.0


def test_compute_match_keywords_scored_against_full_resume_text():
    resume = {**EMPTY_RESUME, "summary": "Experienced Python backend engineer"}
    jd = {**EMPTY_JD_ANALYSIS, "keywords": ["Python"]}
    result = compute_match(resume, jd)
    assert result["categories"]["keywords"] == 100.0


def test_compute_match_skills_weighs_required_above_preferred():
    resume = {**EMPTY_RESUME, "skills": {**EMPTY_RESUME["skills"], "tools": ["python"]}}
    jd = {**EMPTY_JD_ANALYSIS, "required_skills": ["Python"], "preferred_skills": ["Docker"]}
    result = compute_match(resume, jd)
    # required_skills weighted 2x, preferred 1x -> matched 2 of total 3 -> 66.67%
    assert round(result["categories"]["skills"]) == 67


def test_compute_match_overall_score_is_weighted_average():
    result = compute_match(EMPTY_RESUME, EMPTY_JD_ANALYSIS)
    # sanity: overall must be a plain int/float in [0, 100]
    assert 0 <= result["overall_score"] <= 100
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_matching.py -v`
Expected: FAIL — `WEIGHTS`/`compute_match` don't exist yet.

- [ ] **Step 3: Append to `backend/app/core/matching.py`**

```python
from app.core.timeutil import utcnow

WEIGHTS = {
    "skills": 0.30,
    "experience": 0.20,
    "responsibilities": 0.15,
    "technology": 0.15,
    "education": 0.10,
    "keywords": 0.05,
    "ats_compatibility": 0.05,
}

DEGREE_LEVELS = ["phd", "doctorate", "master", "bachelor", "associate"]
DEGREE_RANK = {"associate": 1, "bachelor": 2, "master": 3, "phd": 4, "doctorate": 4}


def _extract_year(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"(19|20)\d{2}", text)
    return int(match.group(0)) if match else None


def _extract_years_required(text: str) -> int | None:
    match = re.search(r"(\d+)\+?\s*years?", text.lower())
    return int(match.group(1)) if match else None


def _resume_total_years(experience: list[dict]) -> float:
    total = 0.0
    current_year = utcnow().year
    for entry in experience:
        start = _extract_year(entry.get("start_date"))
        end_raw = (entry.get("end_date") or "").strip().lower()
        end = current_year if end_raw in ("present", "current", "") else _extract_year(entry.get("end_date"))
        if start and end and end >= start:
            total += end - start
    return total


def _score_experience(jd_reqs: list[str], resume_experience: list[dict]) -> tuple[float, list[dict]]:
    resume_years = _resume_total_years(resume_experience)
    requirements = []
    total = 0.0
    matched = 0.0
    for req in jd_reqs:
        required_years = _extract_years_required(req)
        if required_years is None:
            continue
        total += 1
        if resume_years >= required_years:
            status = "strong"
            matched += 1
        elif resume_years >= required_years * 0.7:
            status = "weak"
            matched += 0.5
        else:
            status = "missing"
        requirements.append({"text": req, "category": "experience", "status": status})
    score = (matched / total * 100) if total else 100.0
    return round(score, 10), requirements


def _extract_degree_level(text: str) -> str | None:
    lowered = text.lower()
    for level in DEGREE_LEVELS:
        if level in lowered:
            return level
    return None


def _score_education(jd_reqs: list[str], resume_education: list[dict]) -> tuple[float, list[dict]]:
    if not jd_reqs:
        return 100.0, []

    resume_levels = [_extract_degree_level(e.get("degree") or "") for e in resume_education]
    resume_levels = [level for level in resume_levels if level]
    resume_max_rank = max((DEGREE_RANK[level] for level in resume_levels), default=0)

    requirements = []
    total = 0.0
    matched = 0.0
    for req in jd_reqs:
        level = _extract_degree_level(req)
        if level is None:
            continue
        total += 1
        required_rank = DEGREE_RANK[level]
        if resume_max_rank >= required_rank:
            status = "strong"
            matched += 1
        elif resume_max_rank == required_rank - 1:
            status = "weak"
            matched += 0.5
        else:
            status = "missing"
        requirements.append({"text": req, "category": "education", "status": status})
    score = (matched / total * 100) if total else 100.0
    return round(score, 10), requirements


def _score_prose_overlap(jd_phrases: list[str], text: str) -> float:
    if not jd_phrases:
        return 100.0
    text_tokens = _tokens(text)
    hits = 0
    for phrase in jd_phrases:
        phrase_tokens = _tokens(phrase)
        if not phrase_tokens:
            continue
        overlap_fraction = len(phrase_tokens & text_tokens) / len(phrase_tokens)
        if overlap_fraction >= 0.5:
            hits += 1
    return round((hits / len(jd_phrases)) * 100, 10)


def _flatten_skills(profile: dict) -> set[str]:
    skills = profile.get("skills") or {}
    flat = set()
    for category_list in skills.values():
        for item in category_list:
            flat.add(_normalize(item))
    return flat


def _experience_text(profile: dict) -> str:
    parts = [profile.get("summary") or ""]
    for entry in profile.get("experience") or []:
        parts.append(entry.get("description") or "")
    return " ".join(parts)


def _full_resume_text(profile: dict) -> str:
    parts = [profile.get("summary") or ""]
    for entry in profile.get("experience") or []:
        parts.append(entry.get("title") or "")
        parts.append(entry.get("company") or "")
        parts.append(entry.get("description") or "")
    for entry in profile.get("education") or []:
        parts.append(entry.get("degree") or "")
    for category_list in (profile.get("skills") or {}).values():
        parts.extend(category_list)
    parts.extend(profile.get("projects") or [])
    parts.extend(profile.get("certifications") or [])
    parts.extend(profile.get("achievements") or [])
    return " ".join(parts)


def compute_match(resume_profile: dict, jd_analysis: dict) -> dict:
    resume_terms = _flatten_skills(resume_profile)

    skills_weight_map: dict[str, float] = {s: 2.0 for s in jd_analysis.get("required_skills", [])}
    for s in jd_analysis.get("preferred_skills", []):
        skills_weight_map.setdefault(s, 1.0)
    skills_score, skills_reqs = _score_terms(
        list(skills_weight_map.keys()), resume_terms, skills_weight_map, category="skills"
    )

    tech_score, tech_reqs = _score_terms(
        jd_analysis.get("technologies", []), resume_terms, None, category="technology"
    )

    exp_score, exp_reqs = _score_experience(
        jd_analysis.get("experience_requirements", []), resume_profile.get("experience") or []
    )

    edu_score, edu_reqs = _score_education(
        jd_analysis.get("education_requirements", []), resume_profile.get("education") or []
    )

    resp_score = _score_prose_overlap(jd_analysis.get("responsibilities", []), _experience_text(resume_profile))
    keywords_score = _score_prose_overlap(jd_analysis.get("keywords", []), _full_resume_text(resume_profile))
    ats_score = round((skills_score + keywords_score) / 2, 10)

    categories = {
        "skills": round(skills_score),
        "experience": round(exp_score),
        "education": round(edu_score),
        "technology": round(tech_score),
        "keywords": round(keywords_score),
        "responsibilities": round(resp_score),
        "ats_compatibility": round(ats_score),
    }
    overall_score = round(sum(categories[c] * WEIGHTS[c] for c in WEIGHTS))
    requirements = skills_reqs + tech_reqs + exp_reqs + edu_reqs

    return {"overall_score": overall_score, "categories": categories, "requirements": requirements}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_matching.py -v`
Expected: PASS (23/23 — 12 from Task 4 + 11 new).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 184 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/matching.py backend/tests/test_matching.py
git commit -m "feat(backend): matching.py part 2 — compute_match"
```

---

### Task 6: `ats_score.py` — standalone resume ATS score

**Files:**
- Create: `backend/app/core/ats_score.py`
- Test: `backend/tests/test_ats_score.py`

**Interfaces:**
- Consumes: nothing (pure Python).
- Produces: `def compute_ats_score(profile: dict) -> dict` — Task 8's route calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_ats_score.py
from app.core.ats_score import compute_ats_score

FULL_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Experienced backend engineer with a track record of shipping reliable, scalable systems for high-growth teams.",
    "education": [{"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"}],
    "experience": [
        {
            "title": "Senior Engineer", "company": "Acme Corp", "start_date": "2020", "end_date": "Present",
            "description": "Led migration of 12 services to Kubernetes, reducing deploy time by 40 percent and cutting infrastructure costs.\nBuilt internal tooling adopted by 30 engineers across the organization, improving developer velocity.",
        }
    ],
    "projects": [],
    "skills": {"programming": ["Python"], "data": [], "cloud": ["AWS"], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [],
    "languages": [],
    "achievements": [],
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


def test_full_profile_scores_high_with_no_issues():
    result = compute_ats_score(FULL_PROFILE)
    assert result["score"] >= 90
    assert result["issues"] == []


def test_empty_profile_scores_low_with_multiple_issues():
    result = compute_ats_score(EMPTY_PROFILE)
    assert result["score"] < 30
    checks = {issue["check"] for issue in result["issues"]}
    assert "contact_info" in checks
    assert "core_sections" in checks
    assert "summary" in checks


def test_missing_contact_info_flagged():
    profile = {**FULL_PROFILE, "personal_information": {"name": "Jane", "email": None, "phone": None}}
    result = compute_ats_score(profile)
    assert any(i["check"] == "contact_info" for i in result["issues"])


def test_bullets_without_metrics_or_verbs_flagged():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Worked on stuff.\nHelped with things."}
    ]}
    result = compute_ats_score(profile)
    assert any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_bullet_with_digit_counts_as_quantified():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Reduced latency by 40 percent."}
    ]}
    result = compute_ats_score(profile)
    assert not any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_bullet_starting_with_action_verb_counts_as_quantified():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Led the migration effort across three teams."}
    ]}
    result = compute_ats_score(profile)
    assert not any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_score_is_between_0_and_100():
    for profile in (FULL_PROFILE, EMPTY_PROFILE):
        result = compute_ats_score(profile)
        assert 0 <= result["score"] <= 100
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_ats_score.py -v`
Expected: FAIL — `app.core.ats_score` doesn't exist yet.

- [ ] **Step 3: Write `backend/app/core/ats_score.py`**

```python
import re

ACTION_VERBS = {
    "led", "built", "designed", "improved", "managed", "developed", "created",
    "implemented", "launched", "increased", "decreased", "reduced", "optimized",
    "architected", "delivered", "drove", "spearheaded", "established", "automated",
    "migrated", "scaled", "mentored", "coordinated", "reduced",
}


def _has_metric_or_verb(bullet: str) -> bool:
    if re.search(r"\d", bullet):
        return True
    first_word_match = re.match(r"[a-zA-Z]+", bullet.strip())
    if first_word_match and first_word_match.group(0).lower() in ACTION_VERBS:
        return True
    return False


def compute_ats_score(profile: dict) -> dict:
    issues: list[dict] = []
    points = 0.0

    personal = profile.get("personal_information") or {}
    if personal.get("email") and personal.get("phone"):
        points += 20
    else:
        issues.append({"check": "contact_info", "message": "Missing email or phone number", "severity": "warning"})

    experience = profile.get("experience") or []
    education = profile.get("education") or []
    skills = profile.get("skills") or {}
    has_skills = any(skills.get(category) for category in skills)
    if experience and education and has_skills:
        points += 25
    else:
        missing = [
            name
            for name, present in [("experience", bool(experience)), ("education", bool(education)), ("skills", has_skills)]
            if not present
        ]
        issues.append({"check": "core_sections", "message": f"Missing section(s): {', '.join(missing)}", "severity": "warning"})

    summary = (profile.get("summary") or "").strip()
    if summary:
        points += 10
    else:
        issues.append({"check": "summary", "message": "No professional summary found", "severity": "warning"})

    descriptions = [e.get("description") for e in experience if e.get("description")]
    bullets = []
    for description in descriptions:
        bullets.extend(line.strip() for line in description.split("\n") if line.strip())

    if bullets:
        quantified = sum(1 for bullet in bullets if _has_metric_or_verb(bullet))
        fraction = quantified / len(bullets)
        points += 25 * fraction
        if fraction < 0.5:
            issues.append({
                "check": "quantified_bullets",
                "message": f"{quantified} of {len(bullets)} experience bullets have no metric or action verb",
                "severity": "warning",
            })
    else:
        issues.append({"check": "quantified_bullets", "message": "No experience bullet points found", "severity": "warning"})

    total_length = len(summary) + sum(len(d or "") for d in descriptions)
    if 200 <= total_length <= 6000:
        points += 10
    else:
        issues.append({"check": "length", "message": "Resume content looks too short or too long", "severity": "warning"})

    empty_experience = sum(1 for e in experience if not any([e.get("title"), e.get("company"), e.get("description")]))
    empty_education = sum(1 for e in education if not any([e.get("degree"), e.get("institution")]))
    if empty_experience == 0 and empty_education == 0:
        points += 10
    else:
        issues.append({"check": "empty_entries", "message": "Some experience or education entries are empty", "severity": "warning"})

    return {"score": round(points), "issues": issues}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_ats_score.py -v`
Expected: PASS (7/7).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 191 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/ats_score.py backend/tests/test_ats_score.py
git commit -m "feat(backend): ats_score module — standalone resume ATS check"
```

---

### Task 7: `GET /api/job-descriptions/{id}/match` route

**Files:**
- Modify: `backend/app/api/job_descriptions.py`
- Test: `backend/tests/test_job_description_match_route.py`

**Interfaces:**
- Consumes: `compute_match` (Task 5), `JobDescription.analysis` (Task 1), `User.resume`/`Resume.structured_profile` (Spec 1).
- Produces: `GET /api/job-descriptions/{id}/match` — Task 10's frontend calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_match_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.user import User, UserRole

ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [], "projects": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    return TestClient(app), db_session


def test_match_404s_when_jd_not_analyzed(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="x@example.com", password_hash="x", full_name="X", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404


def test_match_404s_when_no_resume(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="y@example.com", password_hash="x", full_name="Y", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404


def test_match_returns_computed_result(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="z@example.com", password_hash="x", full_name="Z", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["overall_score"] == 100  # only required_skills=["Python"], resume has python -> strong match
    assert body["categories"]["skills"] == 100


def test_match_404s_for_non_owner(app_client):
    client, db_session = app_client
    owner = User(id=str(uuid.uuid4()), email="owner@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add_all([owner, other])
    db_session.commit()
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=owner.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_match_route.py -v`
Expected: FAIL — 404s on the route, which doesn't exist yet.

- [ ] **Step 3: Add the route to `backend/app/api/job_descriptions.py`**

Add to the imports:

```python
from app.core.matching import compute_match
```

Append the route (after `analyze_job_description_route`, at the end of the file):

```python
@router.get("/{job_description_id}/match")
def match_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    if jd.analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This job description hasn't been analyzed yet")

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    result = compute_match(resume.structured_profile or {}, jd.analysis)
    return {"data": result, "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_description_match_route.py -v`
Expected: PASS (4/4).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 193 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/tests/test_job_description_match_route.py
git commit -m "feat(backend): GET /api/job-descriptions/{id}/match"
```

---

### Task 8: `GET /api/resume/ats-score` route

**Files:**
- Modify: `backend/app/api/resume.py`
- Test: `backend/tests/test_resume_ats_score_route.py`

**Interfaces:**
- Consumes: `compute_ats_score` (Task 6), `User.resume`/`Resume.structured_profile` (Spec 1).
- Produces: `GET /api/resume/ats-score` — Task 11's frontend calls this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_resume_ats_score_route.py
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

PROFILE = {
    "personal_information": {"name": "Jane", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Experienced engineer.",
    "education": [{"degree": "BS CS", "institution": "State U", "start_date": "2016", "end_date": "2020"}],
    "experience": [{"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Led migration of 5 services."}],
    "projects": [], "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    return TestClient(app), db_session


def test_ats_score_404s_when_no_resume(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="none@example.com", password_hash="x", full_name="None", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume/ats-score")
    assert resp.status_code == 404


def test_ats_score_returns_computed_result(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="has@example.com", password_hash="x", full_name="Has", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume/ats-score")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "score" in body
    assert "issues" in body
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resume_ats_score_route.py -v`
Expected: FAIL — 404 on a route that doesn't exist yet (bare-router mount
returns FastAPI's default 404, not the app envelope — still a fail either
way since the assertion on `body["score"]` errors first for the 200 test).

- [ ] **Step 3: Add the route to `backend/app/api/resume.py`**

Add to the imports:

```python
from app.core.ats_score import compute_ats_score
```

Append the route (at the end of the file, after `download_resume`):

```python
@router.get("/ats-score")
def get_resume_ats_score(current_user: User = Depends(get_current_user)):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")
    return {"data": compute_ats_score(resume.structured_profile or {}), "error": None}
```

Note: this route has no path parameter, so it must be declared **before**
any existing route it could collide with — check `resume.py`'s existing
routes (`GET ""`, `GET "/download"`) are structurally distinct from
`GET "/ats-score"`, so ordering doesn't matter here (same "no collision"
situation Spec 2 documented for its own list/detail split), but keep it
grouped with `download_resume` at the end of the file for readability.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_resume_ats_score_route.py -v`
Expected: PASS (2/2).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 197 passed, 2 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/resume.py backend/tests/test_resume_ats_score_route.py
git commit -m "feat(backend): GET /api/resume/ats-score"
```

---

### Task 9: Frontend — types + 3 proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts` (append)
- Modify: `frontend/src/app/api/job-descriptions/[id]/route.ts` (no change — new sibling files instead)
- Create: `frontend/src/app/api/job-descriptions/[id]/analyze/route.ts`
- Create: `frontend/src/app/api/job-descriptions/[id]/match/route.ts`
- Create: `frontend/src/app/api/resume/ats-score/route.ts`

**Interfaces:**
- Consumes: `proxyToBackend` (`@/lib/proxy`, Spec 1/2, unchanged).
- Produces: `JobDescriptionAnalysis`, `JdRequirementStatus`, `MatchResult`, `AtsIssue`, `AtsScoreResult` types in `@/lib/types`; `JobDescription` type extended with `analysis`/`analyzed_at` — Tasks 10-11 import these. Browser-reachable `POST /api/job-descriptions/[id]/analyze`, `GET /api/job-descriptions/[id]/match`, `GET /api/resume/ats-score`.

- [ ] **Step 1: Append to `frontend/src/lib/types.ts`**

```typescript
export type JobDescriptionAnalysis = {
  required_skills: string[];
  preferred_skills: string[];
  responsibilities: string[];
  qualifications: string[];
  experience_requirements: string[];
  education_requirements: string[];
  technologies: string[];
  certifications: string[];
  keywords: string[];
  soft_skills: string[];
};

export type JdRequirementStatus = "strong" | "weak" | "missing";

export type MatchRequirement = {
  text: string;
  category: string;
  status: JdRequirementStatus;
};

export type MatchResult = {
  overall_score: number;
  categories: Record<string, number>;
  requirements: MatchRequirement[];
};

export type AtsIssue = {
  check: string;
  message: string;
  severity: "warning";
};

export type AtsScoreResult = {
  score: number;
  issues: AtsIssue[];
};
```

Then change the existing `JobDescription` type:

```typescript
export type JobDescription = JobDescriptionSummary & {
  source_url: string | null;
  raw_text: string;
  analysis: JobDescriptionAnalysis | null;
  analyzed_at: string | null;
};
```

- [ ] **Step 2: Write `frontend/src/app/api/job-descriptions/[id]/analyze/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const force = request.nextUrl.searchParams.get("force") === "true";
  const path = `/api/job-descriptions/${id}/analyze${force ? "?force=true" : ""}`;
  return proxyToBackend(path, request, { csrf: true });
}
```

- [ ] **Step 3: Write `frontend/src/app/api/job-descriptions/[id]/match/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/job-descriptions/${id}/match`, request);
}
```

- [ ] **Step 4: Write `frontend/src/app/api/resume/ats-score/route.ts`**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/resume/ats-score", request);
}
```

- [ ] **Step 5: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/lib/types.ts "frontend/src/app/api/job-descriptions/[id]/analyze" "frontend/src/app/api/job-descriptions/[id]/match" frontend/src/app/api/resume/ats-score
git commit -m "feat(frontend): matching/ATS types + proxy routes"
```

---

### Task 10: Frontend — `MatchPanel` component, wired into the JD detail page

**Files:**
- Create: `frontend/src/components/job-descriptions/MatchPanel.tsx`
- Modify: `frontend/src/app/(app)/job-descriptions/[id]/page.tsx`

**Interfaces:**
- Consumes: `POST /api/job-descriptions/[id]/analyze`, `GET /api/job-descriptions/[id]/match` (Task 9), `MatchResult`/`JdRequirementStatus` types (Task 9), `@/components/ui/button` (Phase 1), `serverGet` + `GET /api/resume` (Spec 1, unchanged — used only to detect whether a resume exists).
- Produces: `MatchPanel` component rendered on the JD detail page.

- [ ] **Step 1: Write `frontend/src/components/job-descriptions/MatchPanel.tsx`**

```tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { MatchResult } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  skills: "Skills",
  experience: "Experience",
  education: "Education",
  technology: "Technology",
  keywords: "Keywords",
  responsibilities: "Responsibilities",
  ats_compatibility: "ATS Compatibility",
};

const STATUS_LABELS = {
  strong: "Strongly matched",
  weak: "Weakly evidenced",
  missing: "Missing",
} as const;

const STATUS_COLORS = {
  strong: "text-emerald-600 dark:text-emerald-400",
  weak: "text-amber-600 dark:text-amber-400",
  missing: "text-destructive",
} as const;

export function MatchPanel({
  jobDescriptionId,
  initiallyAnalyzed,
  hasResume,
}: {
  jobDescriptionId: string;
  initiallyAnalyzed: boolean;
  hasResume: boolean;
}) {
  const [result, setResult] = useState<MatchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analyzed, setAnalyzed] = useState(initiallyAnalyzed);

  async function runMatch(force: boolean) {
    setLoading(true);
    setError(null);
    try {
      if (!analyzed || force) {
        const analyzeRes = await fetch(
          `/api/job-descriptions/${jobDescriptionId}/analyze${force ? "?force=true" : ""}`,
          { method: "POST" }
        );
        if (!analyzeRes.ok) {
          const body = await analyzeRes.json().catch(() => null);
          setError(body?.error?.message ?? "Couldn't analyze this job description");
          return;
        }
        setAnalyzed(true);
      }

      const matchRes = await fetch(`/api/job-descriptions/${jobDescriptionId}/match`);
      if (!matchRes.ok) {
        const body = await matchRes.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't compute a match score");
        return;
      }
      const body = await matchRes.json();
      setResult(body.data as MatchResult);
    } finally {
      setLoading(false);
    }
  }

  const grouped = result
    ? {
        strong: result.requirements.filter((r) => r.status === "strong"),
        weak: result.requirements.filter((r) => r.status === "weak"),
        missing: result.requirements.filter((r) => r.status === "missing"),
      }
    : null;

  return (
    <div className="mt-8 flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-lg font-semibold">Resume Match</h2>
        <div className="flex items-center gap-2">
          {result && (
            <Button variant="ghost" size="sm" onClick={() => runMatch(true)} disabled={loading || !hasResume}>
              Re-analyze
            </Button>
          )}
          <Button size="sm" onClick={() => runMatch(false)} disabled={loading || !hasResume}>
            {loading ? "Analyzing..." : analyzed ? "View Match" : "Analyze Match"}
          </Button>
        </div>
      </div>

      {!hasResume && <p className="text-sm text-muted-foreground">Upload a resume first to see how it matches this job.</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}

      {result && grouped && (
        <div className="flex flex-col gap-6">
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
                <span className={`text-sm font-medium ${STATUS_COLORS[status]}`}>{STATUS_LABELS[status]}</span>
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
import { serverGet } from "@/lib/api";
import type { JobDescription, Resume } from "@/lib/types";

export default async function JobDescriptionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobDescription>(`/api/job-descriptions/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const jd = body.data;
  const { body: resumeBody } = await serverGet<Resume>("/api/resume");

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
    </main>
  );
}
```

- [ ] **Step 3: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 4: Run `npm run build`**

Must succeed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/job-descriptions/MatchPanel.tsx "frontend/src/app/(app)/job-descriptions/[id]/page.tsx"
git commit -m "feat(frontend): MatchPanel wired into the JD detail page"
```

---

### Task 11: Frontend — `AtsScorePanel` component, wired into the resume page

**Files:**
- Create: `frontend/src/components/resume/AtsScorePanel.tsx`
- Modify: `frontend/src/app/(app)/resume/page.tsx`

**Interfaces:**
- Consumes: `GET /api/resume/ats-score` (Task 9), `AtsScoreResult` type (Task 9), `serverGet` (`@/lib/api`, Spec 1/2).
- Produces: `AtsScorePanel` component rendered on the resume page.

- [ ] **Step 1: Write `frontend/src/components/resume/AtsScorePanel.tsx`**

```tsx
import type { AtsScoreResult } from "@/lib/types";

export function AtsScorePanel({ result }: { result: AtsScoreResult }) {
  return (
    <div className="mb-8 flex flex-col gap-3 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">ATS Score</h2>
        <span className="text-2xl font-semibold">{result.score}/100</span>
      </div>
      {result.issues.length === 0 ? (
        <p className="text-sm text-emerald-600 dark:text-emerald-400">No issues found</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {result.issues.map((issue) => (
            <li key={issue.check} className="text-sm text-amber-600 dark:text-amber-400">
              {issue.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
```

Not a client component — no interactivity, no button, purely presentational
(receives its data as a prop from the server-component page), same
category as `JobDescriptionSummary`-driven list rendering in Spec 2.

- [ ] **Step 2: Modify `frontend/src/app/(app)/resume/page.tsx`**

Replace the whole file:

```tsx
import { AtsScorePanel } from "@/components/resume/AtsScorePanel";
import { ResumeEditor } from "@/components/resume/ResumeEditor";
import { ResumeUpload } from "@/components/resume/ResumeUpload";
import { serverGet } from "@/lib/api";
import type { AtsScoreResult, Resume } from "@/lib/types";

export default async function ResumePage() {
  const { body } = await serverGet<Resume>("/api/resume");

  let atsResult: AtsScoreResult | null = null;
  if (body.data) {
    const atsResponse = await serverGet<AtsScoreResult>("/api/resume/ats-score");
    atsResult = atsResponse.body.data;
  }

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">My Resume</h1>
      {atsResult && <AtsScorePanel result={atsResult} />}
      {body.data ? <ResumeEditor resume={body.data} /> : <ResumeUpload />}
    </main>
  );
}
```

- [ ] **Step 3: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 4: Run `npm run build`**

Must succeed.

- [ ] **Step 5: Manual verification**

With both servers running, log in with a user that has an uploaded
resume: visit `/resume`, confirm the ATS score panel renders above the
editor with a score and issue list (or "No issues found"). Visit a saved
job description's detail page, click "Analyze Match", confirm it calls
the LLM once, shows the overall score + category bars + missing/weak/
strong lists; revisit the page and click "View Match" again, confirm a
second `/analyze` call is NOT made (network tab) — only `/match`. Click
"Re-analyze", confirm the LLM is called again.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/resume/AtsScorePanel.tsx "frontend/src/app/(app)/resume/page.tsx"
git commit -m "feat(frontend): AtsScorePanel wired into the resume page"
```

---

## Final Verification

- [ ] **Backend:** from `backend/`, run `pytest -v` — expect 197 passed, 2
  skipped, 0 failed (the two skips are the no-API-key LLM tests from Spec
  2 and this spec; if a real key is present, both should PASS instead of
  skip — either outcome is fine, a FAIL is not).
- [ ] **Frontend:** from `frontend/`, run `npm run test` — expect all
  pre-existing 27 tests still passing (this spec adds no new frontend
  unit tests — `MatchPanel`/`AtsScorePanel` are exercised manually, same
  reasoning Spec 2 gave for its own thin frontend surfaces; all the real
  logic this spec adds lives in `matching.py`/`ats_score.py`, which get
  full backend unit coverage instead).
- [ ] **Frontend build:** from `frontend/`, run `npm run build` — expect a
  successful production build with no type errors.
- [ ] **End-to-end manual walkthrough:** with both servers running, in a
  browser: log in → upload a resume (or use an existing one) → visit
  `/resume`, confirm the ATS panel shows a real score → visit a saved JD
  → click "Analyze Match" → confirm the score breakdown renders with a
  sensible-looking overall percentage and missing/weak/strong lists that
  correspond to what's actually in the JD text vs. the resume → click
  "Re-analyze" → confirm it re-runs.
