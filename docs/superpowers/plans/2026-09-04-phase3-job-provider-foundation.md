# Phase 3 Spec 1: Job Provider Foundation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `JobProvider` abstraction with a working `AdzunaProvider` implementation that, given normalized search parameters, returns normalized job results — callable directly (`await provider.search(params)`), with no DB persistence, no API route, and no dedup/matching yet.

**Architecture:** Mirrors the existing `app/core/llm_provider.py` pattern exactly: an ABC (`JobProvider`) plus one concrete implementation (`AdzunaProvider`), exposed through a lazy-singleton, `Depends()`-injectable `get_job_provider()`. Input/output shapes are pydantic schemas in `app/schemas/job.py`, provider-agnostic so a second provider can implement the same interface later. Error handling follows `app/core/url_fetch.py`'s convention: one typed exception (`JobProviderError`), no raw `httpx` exception ever escapes the module, `http_client` is injectable for `httpx.MockTransport`-based tests.

**Tech Stack:** FastAPI, pydantic, httpx (already a dependency) — no new packages.

## Global Constraints

- No FastAPI routes and no SQLAlchemy models in this spec — `JobSearchParams`/`NormalizedJob`/`JobSearchResult` are plain pydantic, not persisted. Persistence and the search endpoint are Spec 2.
- `JobProviderError` is the only exception type raised out of `app/core/job_provider.py` — network failure, timeout, non-2xx, or a malformed top-level response all become `JobProviderError`; a raw `httpx` exception must never escape. Same convention as `UrlFetchError` in `app/core/url_fetch.py`.
- A malformed *individual* job entry (missing an optional field) is normalized with that field `None`/empty — never dropped, never fatal. Only a structurally broken response (missing `results`, non-JSON body, non-2xx status) raises.
- Timeout is 10 seconds, matching `url_fetch.py`'s `FETCH_TIMEOUT_SECONDS` convention.
- No retry logic — the caller (Spec 2's endpoint) decides whether to retry.
- `AdzunaProvider.search(..., http_client: httpx.AsyncClient | None = None)` — same injectable-client pattern as `fetch_and_extract_text`. Tests use `httpx.MockTransport`; no live Adzuna API calls in the test suite.
- Country is configurable per search (`JobSearchParams.country`, default `"gb"`), not hardcoded — `AdzunaProvider` builds its request URL from whatever code is passed.
- `currency` on `NormalizedJob` comes from a static per-country lookup table, never parsed out of the Adzuna response (Adzuna's job payload doesn't carry a currency field).
- `experience_level` is deliberately **not** a field on `NormalizedJob` — inferring it needs AI judgment, which belongs to Spec 3, not provider-level normalization.
- `get_job_provider()` lazily constructs a single `AdzunaProvider` on first use, matching `get_llm_provider()` — importing `job_provider.py` never requires `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` to be set, only calling the provider does.

---

### Task 1: Job schemas (`app/schemas/job.py`)

**Files:**
- Create: `backend/app/schemas/job.py`
- Test: `backend/tests/test_job_schemas.py`

**Interfaces:**
- Consumes: nothing (pure pydantic).
- Produces: `JobSearchParams`, `NormalizedJob`, `JobSearchResult` — Task 2's `AdzunaProvider` and its tests import all three.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_schemas.py
import pytest
from pydantic import ValidationError

from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def test_job_search_params_defaults():
    params = JobSearchParams()
    assert params.keywords is None
    assert params.location is None
    assert params.country == "gb"
    assert params.salary_min is None
    assert params.salary_max is None
    assert params.job_type is None
    assert params.posted_within_days is None
    assert params.page == 1
    assert params.results_per_page == 20


def test_job_search_params_accepts_overrides():
    params = JobSearchParams(
        keywords="data scientist", location="London", country="us",
        salary_min=50000, salary_max=90000, job_type=["full_time", "contract"],
        posted_within_days=7, page=2, results_per_page=50,
    )
    assert params.keywords == "data scientist"
    assert params.country == "us"
    assert params.job_type == ["full_time", "contract"]


def test_normalized_job_requires_core_fields():
    with pytest.raises(ValidationError):
        NormalizedJob()


def test_normalized_job_optional_fields_default_empty_or_none():
    job = NormalizedJob(
        external_id="123", title="Data Scientist", company="Acme",
        location="London", description="Build models.", url="https://example.com/job/123",
    )
    assert job.source == "adzuna"
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.currency is None
    assert job.employment_type is None
    assert job.requirements == []
    assert job.skills == []
    assert job.posted_at is None
    assert job.remote_type is None


def test_job_search_result_wraps_a_page_of_jobs():
    job = NormalizedJob(
        external_id="1", title="Engineer", company="Acme", location="London",
        description="Build things.", url="https://example.com/job/1",
    )
    result = JobSearchResult(jobs=[job], total_results=42, page=1)
    assert result.jobs == [job]
    assert result.total_results == 42
    assert result.page == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_schemas.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.schemas.job'`

- [ ] **Step 3: Write `backend/app/schemas/job.py`**

```python
from datetime import datetime

from pydantic import BaseModel


class JobSearchParams(BaseModel):
    """Provider-agnostic search input. A concrete JobProvider maps these
    onto whatever its own API expects, ignoring fields it has no
    equivalent for."""

    keywords: str | None = None
    location: str | None = None
    country: str = "gb"
    salary_min: int | None = None
    salary_max: int | None = None
    job_type: list[str] | None = None  # subset of: full_time, part_time, contract, permanent
    posted_within_days: int | None = None
    page: int = 1
    results_per_page: int = 20


class NormalizedJob(BaseModel):
    """Common job schema every JobProvider normalizes into — matches
    master-prompt's job-provider integration architecture section."""

    external_id: str
    source: str = "adzuna"
    title: str
    company: str
    location: str
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None
    employment_type: str | None = None
    description: str
    requirements: list[str] = []
    skills: list[str] = []
    url: str
    posted_at: datetime | None = None
    remote_type: str | None = None


class JobSearchResult(BaseModel):
    """One page of search results."""

    jobs: list[NormalizedJob]
    total_results: int
    page: int
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_schemas.py -v`
Expected: PASS (5/5)

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: all prior tests still pass, plus the 5 new ones, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/schemas/job.py backend/tests/test_job_schemas.py
git commit -m "feat(backend): job search/result pydantic schemas"
```

---

### Task 2: `JobProvider` abstraction + `AdzunaProvider`

**Files:**
- Create: `backend/app/core/job_provider.py`
- Modify: `backend/app/config.py`
- Test: `backend/tests/test_job_provider.py`

**Interfaces:**
- Consumes: `JobSearchParams`, `NormalizedJob`, `JobSearchResult` (Task 1).
- Produces: `JobProviderError`, `JobProvider` (ABC), `AdzunaProvider`, `get_job_provider() -> JobProvider` — Spec 2's search endpoint depends on all of these.

- [ ] **Step 1: Add Adzuna credentials to `backend/app/config.py`**

Add two fields to the `Settings` class, directly after `ANTHROPIC_MODEL`:

```python
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
```

- [ ] **Step 2: Write the failing tests**

```python
# backend/tests/test_job_provider.py
from datetime import datetime, timezone

import httpx
import pytest

from app.core.job_provider import AdzunaProvider, JobProviderError, get_job_provider
from app.schemas.job import JobSearchParams

ADZUNA_RESPONSE_FULL = {
    "count": 1,
    "results": [
        {
            "id": "123456",
            "title": "Senior Data Scientist",
            "company": {"display_name": "Acme Corp"},
            "location": {"display_name": "London, UK"},
            "salary_min": 60000.0,
            "salary_max": 80000.0,
            "contract_time": "full_time",
            "contract_type": "permanent",
            "description": "Build ML models for a growing team.",
            "redirect_url": "https://www.adzuna.co.uk/jobs/123456",
            "created": "2026-08-01T09:30:00Z",
        }
    ],
}

ADZUNA_RESPONSE_SPARSE = {
    "count": 1,
    "results": [
        {
            "id": "999",
            "title": "Analyst",
            "company": {"display_name": "Beta Ltd"},
            "location": {"display_name": "Manchester, UK"},
            "description": "Analyze data.",
            "redirect_url": "https://www.adzuna.co.uk/jobs/999",
        }
    ],
}

ADZUNA_RESPONSE_EMPTY = {"count": 0, "results": []}


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_search_maps_params_to_adzuna_query_and_url():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json=ADZUNA_RESPONSE_EMPTY)

    provider = AdzunaProvider(app_id="id123", app_key="key456")
    params = JobSearchParams(
        keywords="data scientist", location="London", country="gb",
        salary_min=50000, salary_max=90000, job_type=["full_time", "contract"],
        posted_within_days=7, page=2, results_per_page=10,
    )
    client = _client(handler)
    await provider.search(params, http_client=client)
    await client.aclose()

    assert "/v1/api/jobs/gb/search/2" in captured["url"]
    assert "app_id=id123" in captured["url"]
    assert "app_key=key456" in captured["url"]
    assert "what=data" in captured["url"] or "what=data+scientist" in captured["url"]
    assert "where=London" in captured["url"]
    assert "salary_min=50000" in captured["url"]
    assert "salary_max=90000" in captured["url"]
    assert "full_time=1" in captured["url"]
    assert "contract=1" in captured["url"]
    assert "part_time" not in captured["url"]
    assert "permanent" not in captured["url"]
    assert "max_days_old=7" in captured["url"]
    assert "results_per_page=10" in captured["url"]


@pytest.mark.asyncio
async def test_search_normalizes_a_full_job_entry():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert result.total_results == 1
    assert result.page == 1
    job = result.jobs[0]
    assert job.external_id == "123456"
    assert job.source == "adzuna"
    assert job.title == "Senior Data Scientist"
    assert job.company == "Acme Corp"
    assert job.location == "London, UK"
    assert job.salary_min == 60000.0
    assert job.salary_max == 80000.0
    assert job.currency == "GBP"
    assert job.employment_type == "full_time_permanent"
    assert job.url == "https://www.adzuna.co.uk/jobs/123456"
    assert job.posted_at == datetime(2026, 8, 1, 9, 30, tzinfo=timezone.utc)
    assert job.requirements == []
    assert job.skills == []


@pytest.mark.asyncio
async def test_search_normalizes_currency_by_country():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="us"), http_client=client)
    await client.aclose()

    assert result.jobs[0].currency == "USD"


@pytest.mark.asyncio
async def test_search_handles_missing_optional_fields_without_raising():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_SPARSE)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    job = result.jobs[0]
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.employment_type is None
    assert job.posted_at is None


@pytest.mark.asyncio
async def test_search_returns_empty_result_set():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_EMPTY)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()

    assert result.jobs == []
    assert result.total_results == 0


@pytest.mark.asyncio
async def test_search_raises_on_non_2xx_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid app_id/app_key"})

    provider = AdzunaProvider(app_id="bad", app_key="bad")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="401"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_malformed_response_missing_results():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0})

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="results"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_non_json_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="JSON"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_remote_type_detects_remote_keyword():
    response = dict(ADZUNA_RESPONSE_FULL)
    response["results"] = [{**ADZUNA_RESPONSE_FULL["results"][0], "description": "Fully remote role, work from anywhere."}]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "remote"


@pytest.mark.asyncio
async def test_remote_type_detects_hybrid_keyword():
    response = dict(ADZUNA_RESPONSE_FULL)
    response["results"] = [{**ADZUNA_RESPONSE_FULL["results"][0], "description": "Hybrid working, 3 days in office."}]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "hybrid"


@pytest.mark.asyncio
async def test_remote_type_defaults_to_on_site():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "on_site"


def test_get_job_provider_returns_singleton_adzuna_provider(monkeypatch):
    import app.core.job_provider as job_provider_module

    monkeypatch.setattr(job_provider_module, "_provider", None)
    first = get_job_provider()
    second = get_job_provider()
    assert first is second
    assert isinstance(first, AdzunaProvider)
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_job_provider.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.job_provider'`

- [ ] **Step 4: Write `backend/app/core/job_provider.py`**

```python
from abc import ABC, abstractmethod
from datetime import datetime
import re

import httpx

from app.config import settings
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"
REQUEST_TIMEOUT_SECONDS = 10.0

# Adzuna's supported country codes and their job-market currency. Adzuna's
# job payload carries no currency field, so this is the only source of
# truth for NormalizedJob.currency.
_CURRENCY_BY_COUNTRY = {
    "at": "EUR", "au": "AUD", "br": "BRL", "ca": "CAD", "ch": "CHF",
    "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR",
    "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN",
    "sg": "SGD", "us": "USD", "za": "ZAR",
}

_JOB_TYPE_FLAGS = {"full_time", "part_time", "contract", "permanent"}

_HYBRID_PATTERN = re.compile(r"\bhybrid\b", re.IGNORECASE)
_REMOTE_PATTERN = re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b", re.IGNORECASE)


class JobProviderError(Exception):
    """Raised for any condition that should surface as a clean error to a
    caller — network failure, timeout, non-2xx response, or a response
    that isn't shaped like a job search result. A raw httpx exception
    must never escape this module."""


class JobProvider(ABC):
    @abstractmethod
    async def search(self, params: JobSearchParams) -> JobSearchResult:
        """Returns one page of normalized job results. Raises
        JobProviderError on any failure."""
        raise NotImplementedError


def _remote_type(title: str, description: str) -> str:
    """Best-effort keyword scan — not authoritative. Checked in
    hybrid-before-remote order since "hybrid" is the more specific claim
    when a listing mentions both."""
    text = f"{title} {description}"
    if _HYBRID_PATTERN.search(text):
        return "hybrid"
    if _REMOTE_PATTERN.search(text):
        return "remote"
    return "on_site"


def _employment_type(raw: dict) -> str | None:
    contract_time = raw.get("contract_time")
    contract_type = raw.get("contract_type")
    if contract_time and contract_type:
        return f"{contract_time}_{contract_type}"
    return contract_type or contract_time


def _posted_at(raw: dict) -> datetime | None:
    created = raw.get("created")
    if not created:
        return None
    try:
        return datetime.fromisoformat(created.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def _normalize_job(raw: dict, country: str) -> NormalizedJob:
    title = raw.get("title") or ""
    description = raw.get("description") or ""
    return NormalizedJob(
        external_id=str(raw.get("id") or ""),
        title=title,
        company=(raw.get("company") or {}).get("display_name") or "",
        location=(raw.get("location") or {}).get("display_name") or "",
        salary_min=raw.get("salary_min"),
        salary_max=raw.get("salary_max"),
        currency=_CURRENCY_BY_COUNTRY.get(country),
        employment_type=_employment_type(raw),
        description=description,
        url=raw.get("redirect_url") or "",
        posted_at=_posted_at(raw),
        remote_type=_remote_type(title, description),
    )


class AdzunaProvider(JobProvider):
    def __init__(self, app_id: str, app_key: str):
        self._app_id = app_id
        self._app_key = app_key

    async def search(
        self, params: JobSearchParams, *, http_client: httpx.AsyncClient | None = None
    ) -> JobSearchResult:
        query: dict[str, str | int] = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "results_per_page": params.results_per_page,
            "content-type": "application/json",
        }
        if params.keywords:
            query["what"] = params.keywords
        if params.location:
            query["where"] = params.location
        if params.salary_min is not None:
            query["salary_min"] = params.salary_min
        if params.salary_max is not None:
            query["salary_max"] = params.salary_max
        if params.posted_within_days is not None:
            query["max_days_old"] = params.posted_within_days
        for job_type in params.job_type or []:
            if job_type in _JOB_TYPE_FLAGS:
                query[job_type] = 1

        url = f"{ADZUNA_BASE_URL}/{params.country}/search/{params.page}"

        client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        owns_client = http_client is None
        try:
            try:
                response = await client.get(url, params=query)
            except httpx.HTTPError as exc:
                raise JobProviderError(f"Adzuna request failed: {exc}") from exc

            if response.status_code >= 400:
                raise JobProviderError(f"Adzuna returned status {response.status_code}")

            try:
                payload = response.json()
            except ValueError as exc:
                raise JobProviderError("Adzuna response was not valid JSON") from exc

            if not isinstance(payload, dict) or "results" not in payload:
                raise JobProviderError("Adzuna response was missing the results field")

            jobs = [_normalize_job(raw, params.country) for raw in payload["results"]]
            return JobSearchResult(jobs=jobs, total_results=payload.get("count", len(jobs)), page=params.page)
        finally:
            if owns_client:
                await client.aclose()


_provider: JobProvider | None = None


def get_job_provider() -> JobProvider:
    """FastAPI dependency — routes take `Depends(get_job_provider)` rather
    than constructing a provider directly, same pattern as
    `get_llm_provider`/`get_storage`. Lazily constructs a single
    AdzunaProvider on first use, not at import time, so importing this
    module never requires ADZUNA_APP_ID/ADZUNA_APP_KEY to be set — only
    actually calling the provider does."""
    global _provider
    if _provider is None:
        _provider = AdzunaProvider(app_id=settings.ADZUNA_APP_ID or "", app_key=settings.ADZUNA_APP_KEY or "")
    return _provider
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_job_provider.py -v`
Expected: PASS (13/13)

- [ ] **Step 6: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: all prior tests still pass, plus the 13 new ones, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/job_provider.py backend/app/config.py backend/tests/test_job_provider.py
git commit -m "feat(backend): JobProvider abstraction + AdzunaProvider"
```

---

## Spec coverage check

- Provider abstraction (`JobProvider` ABC) — Task 2.
- First provider integration (Adzuna) — Task 2.
- Normalized input/output schemas matching master-prompt's common job schema — Task 1.
- Synchronous search, no queue/cache/cron — Task 2's `search()` is a plain `await`, nothing else added.
- Country configurability — `JobSearchParams.country`, Task 1 + Task 2's URL building.
- `remote_type` heuristic — Task 2.
- `experience_level` deliberately excluded — Task 1's schema omits it, noted in both docs.
- Error handling (`JobProviderError`, no raw httpx escapes, malformed-entry tolerance, structurally-broken-response rejection) — Task 2.
- Config (`ADZUNA_APP_ID`/`ADZUNA_APP_KEY`) — Task 2, Step 1.
- Test coverage matching the design doc's list (success+mapping, empty results, non-2xx, timeout, malformed entry, remote heuristic) — Task 2.
