# Phase 6 Spec 2: Performance — Indexes & N+1 Query Batching — Design

Phase 6 Spec 1 (security/rate-limit/validation) is merged. This spec is next per the human-confirmed priority order in `.superpowers/sdd/progress.md`: performance (DB indexes + N+1 batching), before the timezone migration and logging/test-coverage specs.

The 2026-09-12 audit flagged this area generically ("audit_log has zero indexes beyond PK, jobs table missing (title,company,location) index, N+1 in job search's resolve_canonical/count_sources loops and export's per-id db.get loop"). A closer read of every actual query against these tables (below) confirms the N+1s as described but **corrects the index list**: `jobs(title, company, location)` would not be used by any current query — `job_dedup.find_canonical_match`'s cross-source scan filters only on `duplicate_of_job_id IS NULL` and `source != source` (both already indexed) and compares title/company/location in Python after whitespace-normalizing them, which no raw-column index can serve; that scan is explicitly out of scope already (see its own docstring: "a fuzzier or indexed approach is explicitly future work per the Spec 3 design doc"). Tracing every `select(...).where(<table>.<column> >= since)` actually reachable from the Phase 5 admin dashboard (shipped 2026-09-12, one day before this audit) surfaced a materially different, larger, and verified set of missing indexes — the ones this spec adds.

## Scope

### 1. Missing indexes (real, traced to a live unindexed query)

All of these back a `WHERE <col> >= since` / `WHERE <col> == x` / `ORDER BY <col>` reachable from `GET /api/admin/overview`, `GET /api/admin/analytics`, or `GET /api/admin/audit-log` (Phase 5 Spec 4) — every admin page load does a full table scan on each until this spec:

| Table | Column(s) | Query site | Access pattern |
|---|---|---|---|
| `users` | `created_at` | `admin_analytics.py` `get_overview`/`get_analytics` | `>= since` |
| `users` | `last_login_at` | `admin_analytics.py` `get_overview` | `>= since` |
| `resumes` | `uploaded_at` | `admin_analytics.py` `get_overview` | `>= since` |
| `resume_versions` | `created_at` | `admin_analytics.py` `get_overview`/`get_analytics` | `>= since` |
| `jobs` | `first_seen_at` | `admin_analytics.py` `get_analytics` | `>= since` |
| `usage_events` | `provider` | `admin_providers.py` `_provider_row` (called per provider on every `/overview` and `/api/admin/providers` load) | `== row.id`, combined with the already-indexed `created_at` |
| `audit_log` | `user_id` | `admin_analytics.py` `get_audit_log` | `== actor` (optional filter) |
| `audit_log` | `action` | `admin_analytics.py` `get_audit_log` | `== action` (optional filter) |
| `audit_log` | `created_at` | `admin_analytics.py` `get_audit_log` | range filter + `ORDER BY ... DESC` |

`usage_events.provider` gets a composite `(provider, created_at)` index (not two separate single-column ones) because every query that filters on `provider` also filters or orders on `created_at` in the same call (`_provider_row`'s 4 queries) — a composite serves both without SQLite needing to merge two indexes. Every other row above is a single-column index, matching this codebase's existing style (`jobs.source`, `usage_events.user_id`, `usage_events.created_at` are already single-column `index=True`).

Each index: add `index=True` on the model's `mapped_column` (what `tests/conftest.py`'s `Base.metadata.create_all` actually uses) **and** a matching `op.create_index(...)` in a new alembic migration `0011_perf_indexes.py` chained onto the current head (`a7d3e5f19c02`, from `0010_provider_settings.py`) — both are required, the model change alone doesn't touch the real dev/prod SQLite file these tests don't run against.

Out of scope (verified, not touched): `jobs(title, company, location)` (see above — no query would use it); `duplicate_of_job_id`, `jobs.source`, `usage_events.user_id`, `usage_events.created_at`, `job_states.user_id`/`job_states.job_id` (already indexed).

### 2. N+1 batching

**`GET /api/jobs/search`** (`app/api/jobs.py::search_jobs`): after `upsert_jobs`, loops over every result calling `resolve_canonical(db, job)` (one `db.get` per job that has a `duplicate_of_job_id`) then, per unique canonical, `count_sources(db, job.id)` (one aggregate query per job) — up to `2 * results_per_page` (max 50) + `results_per_page` queries per search. `state_for_jobs` right below it is already correctly batched (its own docstring names this exact concern) — these two are the ones that never got the same treatment.

**`POST /api/jobs/export`** (`app/api/jobs.py::export_jobs`): loops over `payload.job_ids` calling `db.get(Job, job_id)` then `resolve_canonical(db, job)` per id — up to `2 * len(job_ids)` queries.

Fix: add two batch functions to `app/core/job_dedup.py` alongside the existing per-job ones (kept, not removed — `match_job` still legitimately resolves a single job per request and stays as-is):

```python
def resolve_canonical_batch(db: Session, jobs: list[Job]) -> dict[str, Job]:
    """Same fallback semantics as resolve_canonical (falls back to the job
    itself if its duplicate_of_job_id points at a since-deleted row), but
    one query for every job in the batch that needs resolving, keyed by
    the ORIGINAL job's id (not the canonical's) so callers can look up
    each input job's resolved canonical directly."""

def count_sources_batch(db: Session, canonical_job_ids: list[str]) -> dict[str, int]:
    """One GROUP BY query: COALESCE(duplicate_of_job_id, id) as canon_id,
    COUNT(*), filtered to canon_id IN canonical_job_ids -- same OR-based
    semantics as count_sources (canonical row itself + every duplicate
    pointing at it), batched."""
```

`search_jobs` and `export_jobs` are rewritten to call these once each instead of looping, preserving today's exact behavior: `search_jobs`'s first-appearance-order dedup and hidden-id exclusion are unchanged (only the per-job `resolve_canonical`/`count_sources` calls move out of the loop), `export_jobs`'s "skip missing ids, collapse duplicates, keep first-appearance order" behavior is unchanged (only `db.get` per id + `resolve_canonical` per id move to two batch calls up front).

`match_job`'s single `resolve_canonical(db, job)` call is unaffected — one job per request, already O(1) additional query, nothing to batch.

## Non-goals

No schema/behavior change to `job_dedup.find_canonical_match`'s linear scan (already-documented future work). No change to `job_states.py` (already batched, per its own docstring). No touch to error handling, logging, the timezone migration, or further test-coverage additions — those stay separate Spec 3/4 per the existing priority order. No production-DB migration is actually *run* by this spec (no deployed environment to run it against yet) — the alembic revision is written and verified with `alembic upgrade head` / `alembic downgrade -1` against a throwaway sqlite file, not applied to `career_intel.db`.

## Testing

Each new index gets a lightweight assertion (query `PRAGMA index_list('<table>')` — or the SQLAlchemy `Inspector.get_indexes()` equivalent, which is dialect-portable — against the test engine) proving the column is actually indexed post-`create_all`, plus running the migration itself both directions against a scratch sqlite file to prove `upgrade`/`downgrade` don't error. Each batch function gets a direct unit test (same behavior as its per-job counterpart, including the "canonical row itself since-deleted, falls back to the job" edge case) plus a query-count regression test on `search_jobs`/`export_jobs` (SQLAlchemy event-listener counting `before_cursor_execute` calls, or an equivalent fixed-query-count assertion) proving the route's query count no longer scales with the number of jobs in the result/request.
