# Phase 3, Spec 4: Job Results Dashboard + Detail + Save/Hide — Design

## Context

Phase 3 (Job Engine) is decomposed into 4 specs:

1. Job provider foundation ✅ done — `JobProvider`/`AdzunaProvider`, normalized schemas.
2. Search + filters ✅ done — `jobs` table (global/shared), `upsert_jobs`, `GET /api/jobs/search`.
3. Matching + dedup ✅ done — `experience_level`, cross-source dedup (`duplicate_of_job_id`, canonical resolution), AI job match scoring (`GET /{job_id}/match`), `source_count` in search results.
4. **UI + save/hide** (this doc) — job results dashboard, job detail page, save/hide.

This is the first spec in Phase 3 that touches the frontend. It also needs one small new backend slice: nothing built in Specs 1–3 persists a per-user "I saved/hid this job" decision, and there is no endpoint to fetch a single job's own fields (only a page of search results, or a job's match score) — so a job detail page has nothing to render on a direct link or page refresh. Both gaps are closed here, in the same pattern as Spec 3's own "small backend addition alongside the main feature" shape.

**Explicitly out of scope for this spec** (deferred to later specs, matching Phase 3's own scope line and the master-prompt's later phases):
- Saved-job status tracking (Saved/Interested/Applied/Interview/Rejected/Offer), notes, sort/filter on the saved list.
- Excel export (master-prompt Phase 4 — Export).
- Search history, scheduled/cron search (master-prompt sections 27, 54 — later phases).
- Match % on every card in the results list — infeasible at list-page scale (see "Match scoring on the list view" below).
- New backend search filters beyond what `GET /api/jobs/search` already accepts (Spec 2) — `experience_level`, company, industry, and skills filtering are noted as future backend work, not built here.
- Free-text AI "why this job matches" explanation — already noted as future work in the Spec 3 design doc; still deferred.

## Match scoring on the list view

Master-prompt's vision shows a match % badge on every job card. Computing a job's match score requires an LLM job-description analysis (`GET /{job_id}/match`, rate-limited 10/minute), and a single search page can return up to 50 jobs — computing it for every card on load is not feasible against that rate limit. This spec shows match % only on the job detail page, where exactly one job's score is computed on demand. Cards show no score.

## Data model

New table, migration 0008, `job_states`:

```python
class JobState(Base):
    __tablename__ = "job_states"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_job_states_user_job"),)

    id: Mapped[str]          # uuid pk
    user_id: Mapped[str]     # FK users.id, indexed
    job_id: Mapped[str]      # FK jobs.id, indexed
    state: Mapped[str]       # "saved" | "hidden" — mutually exclusive, one row per (user, job)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
```

Save and hide are mutually exclusive: setting a job's state to `"hidden"` while it was `"saved"` (or vice versa) overwrites the row rather than allowing both. There is no third "neutral" state value stored — neutral is the absence of a row, cleared via `DELETE`.

## Backend modules

- **`app/models/job_state.py`** — the `JobState` model above.
- **`app/core/job_state.py`** — pure logic, no FastAPI imports, mirrors `job_dedup.py`'s shape:
  - `get_state(db, user_id, job_id) -> str | None`
  - `set_state(db, user_id, job_id, state) -> JobState` — upsert on the unique `(user_id, job_id)` pair.
  - `clear_state(db, user_id, job_id) -> None` — deletes the row if present; no-op if absent.
  - `list_saved(db, user_id) -> list[Job]` — canonical jobs with a `"saved"` row for this user, most-recently-saved first.
  - `hidden_job_ids(db, user_id) -> set[str]` — every job id this user has hidden, for `search_jobs` to exclude.
  - `state_for_jobs(db, user_id, job_ids) -> dict[str, str]` — batch lookup (one query, not N) so `_serialize` can annotate a page of search results without N+1 queries.
- **`app/api/job_states.py`** — new router, included at the same `/api/jobs` prefix as the existing `jobs.router` (two routers sharing one prefix, same pattern FastAPI already supports):
  - `GET /{job_id}` — job detail: resolves to the canonical job first (`resolve_canonical`, so a duplicate's id still resolves), returns `_serialize`'d fields plus the caller's own `state`. 404 if the job doesn't exist.
  - `PUT /{job_id}/state` (CSRF) — body `{"state": "saved" | "hidden"}`, upserts.
  - `DELETE /{job_id}/state` (CSRF) — clears back to neutral.
  - `GET /saved` — the caller's saved jobs, serialized the same shape as a search result.

## Modifications to `app/api/jobs.py`

- **`search_jobs`**: after collapsing to canonicals (Spec 3), exclude any canonical id in `hidden_job_ids(db, current_user.id)` before serializing. `_serialize` gains a `state: str | None` field, filled from one batch `state_for_jobs` call over the page's canonical ids (not a per-job query).
- **`match_job`**: resolve the job to its canonical before checking/caching `analysis` (`job = resolve_canonical(db, job)` right after the existing 404 check). This closes a gap the Spec 3 final review flagged as a deferred Minor: without it, requesting `/match` on a duplicate's id would run and cache its own separate LLM analysis instead of reusing the canonical's, which becomes reachable now that `GET /{job_id}` gives the frontend a reason to link directly to any job id, canonical or not.

## Frontend — API proxies

Mirrors the existing `job-descriptions` proxy pattern (`proxyToBackend`); GET routes with query params forward `request.nextUrl.search`, the same way `resume-versions/compare/route.ts` already does:

- `src/app/api/jobs/search/route.ts` — GET, forwards query string to `/api/jobs/search`.
- `src/app/api/jobs/[id]/route.ts` — GET → `/api/jobs/{id}`.
- `src/app/api/jobs/[id]/match/route.ts` — GET → `/api/jobs/{id}/match`.
- `src/app/api/jobs/[id]/state/route.ts` — PUT/DELETE (csrf: true) → `/api/jobs/{id}/state`.
- `src/app/api/jobs/saved/route.ts` — GET → `/api/jobs/saved`.

## Frontend — pages

- **`/jobs`** — results dashboard. Server component reads Next.js `searchParams`, `serverGet`s `/api/jobs/search` with them forwarded as the query string (same `serverGet` helper `job-descriptions/page.tsx` already uses). `<JobFilters>` (client component) renders keywords/location/country/salary min-max/job type/posted-within-days as real backend query params, plus a client-side remote/hybrid/on-site filter applied to the already-fetched page (filters `remote_type` without a re-fetch); changing any backend-backed filter updates the URL via `router.push`, which re-triggers the server fetch. `<JobCard>` per result: title, company, location, salary, remote_type, posted_at, source, experience_level, a `source_count` badge ("Available on N sources") when `> 1`, and Save/Hide buttons (optimistic UI, `PUT`/`DELETE` to `.../state`). No match %.
- **`/jobs/[id]`** — detail page. Fetches the job via `GET /jobs/[id]`, then triggers `GET /jobs/[id]/match` client-side for the score breakdown (shown once loaded, not blocking the rest of the page). Sections: overview (title/company/location/salary/employment type/remote type/posted date), match breakdown (`overall_score`, per-category scores, `requirements` split into matched/missing), full description, actions (Tailor Resume, Save/Hide, Open Original → `job.url` in a new tab).
- **`/jobs/saved`** — saved-jobs list. Same `<JobCard>` component, sourced from `GET /jobs/saved`; the card's action there is Hide or un-save rather than Save.

## Tailor Resume bridge

The existing tailor flow (Phase 2) operates on a `JobDescription`, not a `Job`. The detail page's "Tailor Resume" button calls the existing `POST /api/job-descriptions` with `{"title": "${job.title} at ${job.company}", "text": job.description}` — no `url`, so it's created with `source="pasted"` under the existing schema, no backend change — then routes to `/job-descriptions/[id]`, where Phase 2's tailor UI already lives. This doesn't distinguish a job-search-originated `JobDescription` from a manually pasted one (the existing schema has no tag for it); that's a minor, acceptable simplification, not a new capability this spec needs to build.

## Testing

- `test_job_state.py`: `set_state`/`get_state`/`clear_state` round trip; setting `"hidden"` on a `"saved"` job overwrites (and vice versa); `list_saved` returns only `"saved"` rows, most-recent first; `hidden_job_ids` and `state_for_jobs` batch-lookup correctness (including for a job the user has no row for at all).
- `test_job_states_route.py`: `PUT`/`DELETE` state transitions (CSRF-guarded); `GET /saved` scoped to the caller only; `GET /{job_id}` 404 on unknown id, resolves a duplicate's id to its canonical's fields, includes the caller's `state`.
- `test_jobs_search_route.py` (extended): a hidden job is excluded from that user's own search results but still visible to another user; `state` field present and correct (`"saved"`, `"hidden"` — though hidden never appears here since it's excluded — or `None`) on serialized results.
- `test_jobs_match_route.py` (extended): requesting `/match` on a duplicate's id resolves to the canonical and reuses/creates the canonical's cached analysis, not a separate one keyed to the duplicate.
- Frontend: component tests for `<JobFilters>`'s URL-sync behavior and `<JobCard>`'s Save/Hide actions, following whatever pattern the existing frontend test suite uses (checked during planning, not assumed here).
