# Phase 3, Spec 2: Search + Filters — Design

## Context

Phase 3 (Job Engine) is decomposed into 4 specs (revised 2026-09-04, narrower per-spec scope than the original draft):

1. Job provider foundation ✅ done — `docs/superpowers/specs/2026-09-04-phase3-job-provider-foundation-design.md`. `JobProvider` ABC, `AdzunaProvider`, `JobSearchParams`/`NormalizedJob`/`JobSearchResult` schemas. No DB, no route.
2. **Search + filters** (this doc) — DB-backed `GET /api/jobs/search`, a `jobs` table, filter param wiring.
3. Matching + dedup — dedup across sources, AI job match scoring.
4. UI — job results dashboard, job detail page, save/hide.

This spec wires Spec 1's provider into a real, persisted, authenticated endpoint. It does **not** add job matching/scoring, cross-source dedup beyond the natural (source, external_id) upsert key, or any frontend — those are Specs 3 and 4.

## Architecture

Two new backend modules:

- `app/models/job.py` — the `Job` SQLAlchemy model (the `jobs` table).
- `app/core/job_upsert.py` — `upsert_jobs(db, normalized_jobs: list[NormalizedJob]) -> list[Job]`, pure DB logic, independently testable against a `db_session` fixture, no HTTP layer.
- `app/api/jobs.py` — `GET /api/jobs/search`, registered as a new router. The route stays thin: build `JobSearchParams` from query params → validate `country` → call `Depends(get_job_provider)`'s `search()` → `upsert_jobs(...)` → serialize → return. `JobProviderError` becomes `HTTPException(502)`, matching `tailor_job_description`'s handling of `TailoringError`.

Authenticated like every other route (`Depends(get_current_user)`) even though `jobs` rows aren't user-owned — this app has no unauthenticated routes, and Spec 4's save/hide will need `current_user` for its own per-user join table regardless.

## `jobs` table

Global/shared across all users — a job listing is objective external data, not a per-user record. Two different users searching the same query upsert into the *same* rows rather than duplicating storage. (Spec 4's "save job" will be a separate per-user join table, `saved_jobs: user_id + job_id` — natural given this.)

Mirrors `NormalizedJob` field-for-field, plus persistence bookkeeping:

```python
class Job(Base):
    __tablename__ = "jobs"

    id: str            # uuid, PK
    source: str
    external_id: str
    # UniqueConstraint(source, external_id)

    title: str
    company: str
    location: str
    salary_min: float | None
    salary_max: float | None
    currency: str | None
    employment_type: str | None
    description: str            # Text
    requirements: list[str]     # JSON
    skills: list[str]           # JSON
    url: str
    posted_at: datetime | None
    remote_type: str | None

    first_seen_at: datetime     # set once, on insert
    last_seen_at: datetime      # bumped every time this job resurfaces in a search
```

No `experience_level` column, same reasoning as `NormalizedJob` — deferred to Spec 3.

Postgres-portable: `JSON`/`DateTime`/`String`/`Text`/`Float`, no native `ARRAY`/`JSONB`, matching the rest of the codebase's schema convention.

## Upsert semantics

On conflict `(source, external_id)`: **update** every field from the fresh `NormalizedJob` (a listing's salary, description, or even title can change after it's first seen) and bump `last_seen_at`. On no match: insert the full row with `first_seen_at == last_seen_at == now`.

`upsert_jobs` does this as a plain "query existing by (source, external_id), update-or-insert per item, single `db.commit()` at the end" loop — no bulk-upsert SQL construct, matching the rest of the codebase's straightforward-over-optimized stance (e.g. the tailor route's `version_number` computation is a simple query, not a window function).

## Endpoint: `GET /api/jobs/search`

Query params, all optional, mapping directly onto `JobSearchParams`:

```
keywords: str | None
location: str | None
country: str = "gb"
salary_min: int | None
salary_max: int | None
job_type: list[str] | None       # repeated query param: job_type=full_time&job_type=contract
posted_within_days: int | None
page: int = 1
results_per_page: int = Query(20, ge=1, le=50)
```

No filters beyond what `JobSearchParams` already carries. Master-prompt's remaining filter list (experience, industry, skills, work authorization) either needs AI judgment (experience — already deferred to Spec 3 by Spec 1's design) or has no reliable Adzuna-native equivalent (skills, work authorization) — out of scope here, same YAGNI stance Spec 1 took.

**Validation:**
- `country` checked against the same country table `AdzunaProvider` already keys its currency lookup on — an unrecognized code is rejected with `400` *before* the provider is ever called. This closes a Minor finding carried over from Spec 1's final review: `country` was accepted unvalidated there because no route yet made it reachable from user input; this route is that reachable point, so the guard lands here.
- `results_per_page` bounded 1-50 via FastAPI's `Query(ge=1, le=50)` — a malformed value 4xxs before touching the provider.

**Errors:**
- Invalid `country` → `400`.
- `JobProviderError` (any provider-side failure) → `502`.

**Rate limit:** `@limiter.limit("10/minute")`, matching the other external-API-hitting routes (`analyze`, `tailor`) — this one hits Adzuna's metered free tier.

**Response:**

```json
{
  "data": {
    "jobs": [ { "id": "...", "source": "adzuna", "external_id": "...", "title": "...", "...": "..." } ],
    "total_results": 847,
    "page": 1
  },
  "error": null
}
```

Each job in `jobs` is the persisted `Job` row (including its internal `id`, which Spec 4's save/hide will reference) serialized to every field `NormalizedJob` carries plus `first_seen_at`/`last_seen_at`.

## Testing

- `test_job_upsert.py` (against a real `db_session`, no mocking): insert-new; update-existing (fields change, `last_seen_at` bumps, `first_seen_at` stays fixed); two different `external_id`s under the same `source` stay distinct rows; two different `source`s with the same `external_id` also stay distinct (the unique key is the pair, not either field alone).
- `test_jobs_search_route.py`: `get_job_provider` overridden with a fake provider returning canned `JobSearchResult`s (same dependency-override pattern the tailor-route tests use for `get_llm_provider`/`get_storage`) — happy path persists and returns jobs with `total_results`/`page`; an invalid `country` returns `400` without the fake provider being called; a `JobProviderError` from the fake provider returns `502`; searching the same query twice re-upserts the same rows (row count unchanged, `last_seen_at` advances) rather than duplicating; the route requires authentication.

## Out of scope (later specs)

- Job matching/scoring against a resume (Spec 3).
- Cross-source dedup beyond the natural `(source, external_id)` upsert key — e.g. the same job posted independently to two different sources with different `external_id`s is not detected as a duplicate here (Spec 3).
- `experience_level` inference (Spec 3).
- Any frontend — job cards, results dashboard, filters UI, job detail page (Spec 4).
- Save/hide and any per-user job state (Spec 4).
- A second job provider or provider-selection logic.
- Caching identical repeated searches, or any request deduplication against Adzuna itself.
