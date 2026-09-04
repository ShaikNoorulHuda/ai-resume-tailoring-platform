# Phase 3, Spec 3: Matching + Dedup — Design

## Context

Phase 3 (Job Engine) is decomposed into 4 specs:

1. Job provider foundation ✅ done — `JobProvider`/`AdzunaProvider`, normalized schemas.
2. Search + filters ✅ done — `jobs` table (global/shared), `upsert_jobs`, `GET /api/jobs/search`.
3. **Matching + dedup** (this doc) — cross-source dedup, AI job match scoring, `experience_level` inference.
4. UI — job results dashboard, job detail page, save/hide.

This spec closes the two things Spec 1's `NormalizedJob` schema deliberately deferred (`experience_level`, and the empty `requirements`/`skills` fields), adds cross-source deduplication beyond Spec 2's `(source, external_id)` upsert key, and adds AI-powered match scoring between a job and the current user's resume/profile. No frontend — same backend-only slice pattern as Specs 1 and 2.

## Architecture

Three new small `app/core/*` modules, each independently testable, no FastAPI imports:

- **`app/core/experience_level.py`** — keyword heuristic (mirrors `job_provider.py`'s `remote_type` heuristic exactly): scans `title` then `description` for level keywords in specificity order, returns `None` if nothing matches rather than guessing.
- **`app/core/job_dedup.py`** — normalizes `(title, company, location)` and finds an existing canonical `Job` with the same normalized triple; also provides `resolve_canonical(db, job)` and a source-count helper for the search route.
- **`app/core/job_matching.py`** — `compute_job_match(resume_profile, user_profile, job, jd_analysis)`, wrapping Phase 2's existing `compute_match` (`app/core/matching.py`) and adding `location`/`salary` categories on top.

`experience_level` and dedup are computed **eagerly**, inside `upsert_jobs` (Spec 2), on every upsert — cheap, deterministic, no LLM. Match scoring's LLM analysis is computed **lazily**, cached on `Job` the same way `JobDescription.analysis` already works — a `GET /{job_id}/match` request triggers it once per job, not once per request.

## `Job` model additions (migration 0007)

```python
experience_level: str | None       # "entry" | "junior" | "mid" | "senior" | "lead" | "principal" | None
duplicate_of_job_id: str | None    # self-referential FK to jobs.id; None means this row is canonical
analysis: dict | None              # JSON, cached LLM analysis (JD_ANALYSIS_KEYS shape) of this job's description
analyzed_at: datetime | None
```

## Experience-level heuristic

Keyword regex over `title` first (most reliable signal), `description` as fallback, checked in specificity order so a title like "Principal Senior Engineer" resolves to `principal`, not `senior`:

1. `principal` (keywords: `principal`)
2. `lead` (keywords: `lead`, `staff`)
3. `senior` (keywords: `senior`, `sr\.?`)
4. `entry`/`junior` (keywords: `entry.level`, `graduate`, `junior`, `jr\.?`, `intern(ship)?`)
5. No match → `None` (not a guessed "mid" default — an unlabeled listing genuinely has no signal, and `None` is filterable as "unspecified" rather than silently wrong).

`"mid"` is a valid stored value but is never *inferred* by this heuristic — it exists for completeness (a future signal source, or manual data) but the keyword scan itself never outputs it, since there's no reliable "mid-level" keyword the way there is for the other five.

## Deduplication

`app/core/job_dedup.py`'s `_normalize(s)`: lowercase, collapse whitespace, strip — applied independently to `title`, `company`, `location`.

Called from `upsert_jobs` (Spec 2) only on the **insert** path (a job already matched by `(source, external_id)` is an update, not a new dedup candidate): look up an existing canonical `Job` (`duplicate_of_job_id IS NULL`) whose normalized `(title, company, location)` matches. If found, the new row's `duplicate_of_job_id` is set to that canonical job's id. If not found, the new row is canonical (`duplicate_of_job_id` stays `None`).

First-seen-with-that-triple wins canonical status, permanently — never recomputed or re-evaluated later, even if an "earlier" job from another source shows up afterward. This keeps the logic simple and avoids a whole re-canonicalization concern; the practical cost is low (a canonical job's own fields, e.g. salary, already get freshened on every re-sighting via Spec 2's upsert semantics regardless of which source triggered it).

`resolve_canonical(db, job)`: returns `job` itself if canonical, else the `Job` its `duplicate_of_job_id` points to.

## Job match scoring

`compute_job_match(resume_profile: dict, user_profile: dict, job: Job, jd_analysis: dict) -> dict`:

1. Calls `compute_match(resume_profile, jd_analysis)` for the 7 existing categories (`skills`, `experience`, `education`, `technology`, `keywords`, `responsibilities`, `ats_compatibility`) and its `requirements` breakdown — reused unchanged.
2. Adds two new categories:
   - **`location`**: `100` if the job is remote and the user's `remote_preference` accepts remote, or `job.location` contains any of `user_profile["preferred_cities"]`/`["preferred_countries"]` (case-insensitive substring); `100` also when the user has set no location preference at all (nothing to violate — the same "100 when there's nothing to check" convention `compute_match`'s own `_score_*` functions already use for an empty JD-requirements list); `0` otherwise.
   - **`salary`**: `100` if `job.salary_max` or `user_profile["salary_min"]` is unset (can't evaluate, don't penalize missing data); `100` if `job.currency != user_profile["salary_currency"]` and both are set (a same-number cross-currency comparison, e.g. £50k vs $50k, would be actively misleading — documented limitation, not solved here); else `100` if `job.salary_max >= user_profile["salary_min"]`, `50` if within 15% of it, `0` otherwise.
3. Recombines with a new `JOB_MATCH_WEIGHTS` (9 categories, summing to 1.0) — the original 7 scaled down ~15% to make room for the 2 new ones:

```python
JOB_MATCH_WEIGHTS = {
    "skills": 0.25, "experience": 0.17, "responsibilities": 0.13, "technology": 0.12,
    "education": 0.08, "keywords": 0.04, "ats_compatibility": 0.04,
    "location": 0.10, "salary": 0.07,
}
```

`requirements` (per-item strong/weak/missing) passes through from `compute_match` unchanged — it already gives "missing skills" (category `skills`, status `missing`) and "strengths" (status `strong`) for free. Master-prompt's free-text "why this job matches" AI explanation is **out of scope** for this spec — it needs a dedicated LLM call per match on top of the analysis call, and the structured breakdown already covers strengths/gaps without that added cost. Can be layered in later without a schema change.

`current_user.profile` may legitimately be `None` (it's lazily created on first `PUT /api/profile` — Phase 2's existing behavior, not new here); the route passes an all-`None`/empty-list `user_profile` dict in that case, which the scoring above already treats as "nothing to check" → 100 on both new categories.

## Endpoints

**`GET /api/jobs/{job_id}/match`**:

- `404` if no `Job` with that id exists.
- `404` "Upload a resume first" if `current_user.resume` is `None` — same message/behavior as the existing `GET /{job_description_id}/match` route.
- If `job.analysis is None`: `analyze_job_description(llm, job.description)` (`502` on `JdAnalysisError`, same as the tailor route), then cache it (`job.analysis`, `job.analyzed_at = utcnow()`) and backfill the two fields Adzuna never populated — `job.skills` ← deduplicated `required_skills + preferred_skills + technologies`, `job.requirements` ← deduplicated `qualifications + experience_requirements + education_requirements` — one `db.commit()` for the backfill+cache together.
- Returns `{"data": compute_job_match(...), "error": None}`.
- Rate-limited `10/minute` (can trigger an LLM call, same as `analyze`/`tailor`). No CSRF (GET, matches every other GET route).

**`GET /api/jobs/search`** (Spec 2, extended): after `upsert_jobs`, resolve every result to its canonical job via `resolve_canonical`, collapse to unique canonicals (a page can otherwise show the same canonical job twice if two of its duplicates both appear in one search's raw results), and add a `source_count` field per serialized job — how many rows (itself plus any duplicates) share that canonical id. Duplicates themselves never appear in a response, only their canonical. `total_results`/`page` stay Adzuna's own corpus-wide numbers (Spec 2's existing, documented semantics) — unaffected by local dedup, which is purely a display-level collapse.

## Testing

- `test_experience_level.py`: title/description keyword cases for each level; specificity ordering (`"Principal Senior Engineer"` → `principal`, not `senior`); no keyword anywhere → `None`.
- `test_job_dedup.py`: normalization (case/whitespace); first-seen-wins canonical assignment; a second source with the same normalized triple gets `duplicate_of_job_id` set to the first; a third source extends the same group rather than starting a new one; a differing triple stays a separate canonical.
- `test_job_matching.py`: location scoring (remote match, city/country substring match, no-preference-set → 100, mismatch → 0); salary scoring (unset-either-side → 100, currency-mismatch → 100, above/near/below the 15% threshold); `JOB_MATCH_WEIGHTS` sums to 1.0; `requirements` passes through from `compute_match` unchanged.
- `test_jobs_match_route.py`: happy path (analyzes, caches, backfills `skills`/`requirements`, scores); a second request reuses the cached analysis (no second LLM call); `404` for a missing resume; `404` for an unknown job id; `502` on analysis failure; works correctly with `current_user.profile is None`.
- `test_jobs_search_route.py` (Spec 2's existing file, extended): searching a second source that resolves to the same normalized triple as an already-persisted job collapses to one result with `source_count == 2`, not two separate rows.

## Out of scope (Spec 4 or later)

- Any frontend — job cards showing `source_count`/match %, filtering by `experience_level`, a "why this job matches" panel.
- Free-text AI-generated match explanations (see above).
- Description-similarity dedup beyond the normalized `(title, company, location)` triple — a documented future refinement, not attempted here (fuzzy/expensive, hard to test deterministically).
- Save/hide, saved-jobs join table.
- Re-canonicalizing a duplicate group after the fact (e.g. if the "wrong" job ended up canonical).
- Cross-currency salary comparison.
