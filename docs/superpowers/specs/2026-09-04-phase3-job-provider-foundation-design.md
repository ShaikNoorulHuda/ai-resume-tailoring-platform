# Phase 3, Spec 1: Job Provider Foundation — Design

## Context

Phase 3 (Job Engine) is decomposed into 4 specs:

1. **Job provider foundation** (this doc) — provider abstraction + first provider (Adzuna) + normalization
2. Search + filters — DB-backed search endpoint, filter params, persistence
3. Matching + dedup — deduplication across sources, AI job match scoring
4. UI — job results dashboard, job detail page, save/hide

This spec covers only #1: a `JobProvider` abstraction and an `AdzunaProvider` implementation that can be called directly (`await provider.search(params)`), returning normalized job data. It does **not** add a database table, an API route, deduplication, or match scoring — those are later specs.

Search is **synchronous**: a caller awaits `provider.search(...)` and gets results back in the same request. No background job queue, no caching layer, no scheduled search (master-prompt §54 "cron/scheduled job search" is out of scope for Phase 3 entirely).

## Architecture

New module `app/core/job_provider.py`, mirroring the existing `app/core/llm_provider.py` pattern (ABC + concrete implementation + lazy-singleton FastAPI dependency, overridable in tests):

```
JobProvider (ABC)
    └── AdzunaProvider

get_job_provider() -> JobProvider   # lazy singleton, Depends()-injectable, overridable in tests
```

Future providers (Indeed, LinkedIn, company career pages — master-prompt §19) implement the same `JobProvider` interface and register their own `get_*_provider()` or a provider-selection mechanism; that selection mechanism is not designed here since only one provider exists.

## Data model

New module `app/schemas/job.py` (pydantic, not persisted — no SQLAlchemy model in this spec).

### `JobSearchParams` (input, provider-agnostic)

```python
class JobSearchParams(BaseModel):
    keywords: str | None = None
    location: str | None = None
    country: str = "gb"                    # Adzuna country code (gb, us, in, ...)
    salary_min: int | None = None
    salary_max: int | None = None
    job_type: list[str] | None = None       # subset of: full_time, part_time, contract, permanent
    posted_within_days: int | None = None
    page: int = 1
    results_per_page: int = 20
```

`AdzunaProvider` maps these onto Adzuna's native query params (`what`, `where`, `salary_min`, `salary_max`, `full_time`/`part_time`/`contract`/`permanent` booleans, `max_days_old`, `page` in the URL path, `results_per_page`). A future provider maps the same object to whatever its own API expects, ignoring fields it has no equivalent for.

### `NormalizedJob` (output — matches master-prompt §19 common schema)

```python
class NormalizedJob(BaseModel):
    external_id: str
    source: str = "adzuna"
    title: str
    company: str
    location: str
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None
    employment_type: str | None = None      # derived from Adzuna's contract_time/contract_type
    description: str
    requirements: list[str] = []            # not populated by Adzuna — Spec 3 concern
    skills: list[str] = []                  # not populated by Adzuna — Spec 3 concern
    url: str
    posted_at: datetime | None = None
    remote_type: str | None = None          # heuristic, see below
```

`experience_level` is deliberately **not** part of this schema. Adzuna gives no signal for it, and inferring it needs judgment closer to AI matching than to provider-level normalization — it belongs in Spec 3, not here.

### `JobSearchResult` (wraps a page of results)

```python
class JobSearchResult(BaseModel):
    jobs: list[NormalizedJob]
    total_results: int
    page: int
```

## Normalization details

- **`employment_type`**: derived from Adzuna's `contract_time` (`full_time`/`part_time`) and `contract_type` (`permanent`/`contract`) fields.
- **`remote_type`**: Adzuna has no dedicated field. Best-effort keyword scan over `title + description` for `remote|hybrid|work from home|wfh` (case-insensitive regex); defaults to `"on_site"` when no match. Documented as best-effort, not authoritative — refinable later without a schema change.
- **`salary_min`/`salary_max`/`currency`**: Adzuna returns `salary_min`/`salary_max` numerically; `currency` isn't in the standard job payload — set from a per-country lookup table keyed by `JobSearchParams.country` (e.g. `gb` → `GBP`), not parsed from the response.
- Fields Adzuna doesn't provide (`requirements`, `skills`) are left as empty lists rather than `None`, so downstream code doesn't need null-checks — consistent with "empty means not yet populated."

## Error handling

Single `JobProviderError(Exception)`, same convention as `app/core/url_fetch.py`'s `UrlFetchError`: raised for any condition that should surface as a clean error to a caller — network failure, timeout, non-2xx response, malformed/unexpected JSON shape. A raw `httpx` exception must never escape `job_provider.py`.

- Timeout: 10 seconds, matching `url_fetch.py`'s `FETCH_TIMEOUT_SECONDS` convention.
- No retry logic in this spec. The caller (Spec 2's search endpoint) decides whether to retry or surface a 502/503.
- A malformed individual job entry in an otherwise-successful response (missing an optional field) is normalized with that field left `None`/empty, not dropped or fatal — only a structurally broken response (missing the results array entirely, non-JSON body) raises `JobProviderError`.

## Config

Additions to `app/config.py`:

```python
ADZUNA_APP_ID: str | None = None
ADZUNA_APP_KEY: str | None = None
```

Note: master-prompt's env var section (§ "environment variables") lists a single `ADZUNA_API_KEY` placeholder. Adzuna's real API requires two credentials — `app_id` and `app_key` — passed as separate query params on every request. This design uses the two-variable form; the master-prompt placeholder is superseded by this doc for Adzuna specifically.

`get_job_provider()` lazily constructs a single `AdzunaProvider` on first use (not at import time), matching `get_llm_provider()` — importing `job_provider.py` never requires the credentials to be set, only calling the provider does.

## Testing

`httpx.MockTransport` with recorded/fixture Adzuna JSON response bodies, same pattern as `app/core/url_fetch.py`'s tests. No live Adzuna API calls in the test suite. `AdzunaProvider.search(..., http_client=...)` takes an injectable `httpx.AsyncClient` for this, same as `fetch_and_extract_text`.

Cases to cover:
- Successful search: correct param mapping to Adzuna's query string, correct normalization of a full job entry.
- Empty result set (`total_results: 0`).
- Non-2xx response from Adzuna (e.g. 401 invalid credentials, 429 rate limited) → `JobProviderError`.
- Timeout → `JobProviderError`.
- A job entry missing optional fields (no salary, no contract_time) → normalizes with `None`s, doesn't raise.
- `remote_type` heuristic: title/description containing "remote"/"hybrid"/neither, each producing the expected value.

## Out of scope (later specs)

- Database persistence of jobs (Spec 2).
- The `/api/jobs/search` route and wiring `JobSearchParams` from query params or `UserProfile` defaults (Spec 2).
- Deduplication across sources (Spec 3).
- AI match scoring, `experience_level` inference (Spec 3).
- Job cards, job detail page, save/hide (Spec 4).
- Any second provider (Indeed, LinkedIn, company career pages) or a provider-selection mechanism across multiple providers.
- Caching, background jobs, scheduled/cron search.
