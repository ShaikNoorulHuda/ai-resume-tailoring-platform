# Phase 6 Spec 2: Performance — Indexes & N+1 Batching — Implementation Plan

**Goal:** Add the 8 verified missing indexes (design doc §1) and batch the 2 verified N+1 query loops (design doc §2). Backend-only. One schema migration (`0011_perf_indexes.py`, additive, reversible), no data migration/backfill.

Design: `docs/superpowers/specs/2026-09-13-phase6-perf-hardening-design.md`

## Global constraints

- Every index needs BOTH `index=True` on the model's `mapped_column` (what `tests/conftest.py`'s `Base.metadata.create_all` uses) AND a matching `op.create_index(...)` in the migration (what a real deployed DB uses) — the two are independent, adding one without the other silently leaves either tests or production unindexed.
- New migration chains onto the current head: `revision` = new value, `down_revision = 'a7d3e5f19c02'` (0010's revision). Follow `0009_usage_events.py`'s `op.create_index('ix_<table>_<col>', '<table>', ['<col>'])` naming exactly; the composite `usage_events` index follows `0009`'s own `ix_usage_events_type_created` composite precedent.
- `resolve_canonical`/`count_sources` (the existing single-job functions) are kept as-is — `match_job` still uses them, correctly, for its one-job-per-request case. Only `search_jobs`/`export_jobs` switch to the new batch functions.
- Batch functions preserve the exact fallback/counting semantics of their single-job counterparts (see design doc's docstrings) — verify each with the same edge-case tests `test_job_dedup.py` already has for the single-job versions, applied to the batch versions.

---

### Task 1: Migration + model indexes

**Files:**
- Modify: `backend/app/models/user.py`, `backend/app/models/resume.py`, `backend/app/models/resume_version.py`, `backend/app/models/job.py`, `backend/app/models/usage_event.py`, `backend/app/models/audit.py`
- New: `backend/migrations/versions/0011_perf_indexes.py`
- Test: new `backend/tests/test_perf_indexes.py`

- [ ] **Step 1:** Add `index=True` to: `User.created_at`, `User.last_login_at`; `Resume.uploaded_at`; `ResumeVersion.created_at`; `Job.first_seen_at`; `AuditLog.user_id`, `AuditLog.action`, `AuditLog.created_at`. For `UsageEvent.provider`, do NOT add a bare `index=True` (that would create a single-column index, not the composite this needs) — the composite index is created only in the migration + verified via `Inspector.get_indexes()`, matching how `0009_usage_events.py`'s `ix_usage_events_type_created` composite has no corresponding single `index=True` on the model either (check that file to confirm the existing precedent before writing this).
- [ ] **Step 2:** Write `test_perf_indexes.py`: for each of the 8 (table, column-or-columns) pairs, assert it appears in `sqlalchemy.inspect(db_session.get_bind()).get_indexes('<table>')` after `conftest.py`'s `create_all` (the `db_session` fixture's engine already has this). Run — expect the `User`/`Resume`/`ResumeVersion`/`Job`/`AuditLog` single-column ones to fail (RED, no index yet); the `usage_events` composite check will also fail since it doesn't exist anywhere yet.
- [ ] **Step 3:** Implement the model changes from Step 1. Re-run — single-column checks now GREEN; composite still RED (models alone can't add it).
- [ ] **Step 4:** Write `migrations/versions/0011_perf_indexes.py`: `upgrade()` creates all 8 indexes via `op.create_index` (the 7 single-column ones matching Step 1's models 1:1, plus `op.create_index('ix_usage_events_provider_created', 'usage_events', ['provider', 'created_at'])`); `downgrade()` drops all 8 in reverse order via `op.drop_index`.
- [ ] **Step 5:** Verify the migration itself against a scratch sqlite file (not `career_intel.db`): create a temp db, `alembic upgrade head` from a base state, confirm no error and the new indexes exist (`sqlite3 <scratch>.db ".indexes usage_events"` or equivalent), then `alembic downgrade -1`, confirm it drops cleanly. Do this manually in this task, not as a pytest test (alembic against a real file, not the in-memory test engine).
- [ ] **Step 6:** Add the composite-index assertion to `test_perf_indexes.py` targeting the same `db_session`-backed inspector — since `create_all` (used by tests) never runs alembic migrations, this composite index is invisible to `Base.metadata.create_all`-based tests no matter what; write the test against a **second, migration-driven** engine within the test (spin up a scratch sqlite file, run `alembic upgrade head` against it, inspect that engine) rather than `db_session`'s. Confirm GREEN.
- [ ] **Step 7:** Run `python -m pytest tests/test_perf_indexes.py -v`, expect all GREEN. Commit:
  ```bash
  git add app/models/user.py app/models/resume.py app/models/resume_version.py app/models/job.py app/models/audit.py migrations/versions/0011_perf_indexes.py tests/test_perf_indexes.py
  git commit -m "feat(backend): add missing indexes on admin-dashboard-scanned columns"
  ```

---

### Task 2: Batch `resolve_canonical`/`count_sources`, rewire `search_jobs`

**Files:**
- Modify: `backend/app/core/job_dedup.py`, `backend/app/api/jobs.py`
- Test: `backend/tests/test_job_dedup.py`, `backend/tests/test_jobs_search_route.py`

- [ ] **Step 1:** Read `app/core/job_dedup.py` and `app/api/jobs.py::search_jobs` in full (current exact code — already read once during design, re-verify unchanged).
- [ ] **Step 2:** Write failing tests in `test_job_dedup.py` for `resolve_canonical_batch`/`count_sources_batch`: mirror every existing single-job test (self, follows-pointer, deleted-canonical-falls-back-to-self — this last case isn't covered by the existing single-job tests either; add it for `resolve_canonical` too while touching this file, same fix cost) plus a genuine multi-job case (3+ jobs, mixed canonical/duplicate/no-pointer, one query-count assertion using a SQLAlchemy `event.listens_for(engine, "before_cursor_execute")` counter proving it doesn't scale with job count).
- [ ] **Step 3:** Implement `resolve_canonical_batch`/`count_sources_batch` per the design doc's signatures.
- [ ] **Step 4:** Run `test_job_dedup.py`, expect GREEN.
- [ ] **Step 5:** Rewrite `search_jobs`'s dedup loop: call `resolve_canonical_batch(db, jobs)` once, then `count_sources_batch(db, [j.id for j in canonical_jobs])` once, replacing the two per-job calls — preserve the exact first-appearance-order + hidden-id-exclusion logic, only the two calls move out of the loop.
- [ ] **Step 6:** Add a query-count regression test to `test_jobs_search_route.py`: search returning N≥3 normalized jobs (some sharing a duplicate relationship, via `db_session.add`-ing pre-existing `Job` rows with `duplicate_of_job_id` set before the search call, matching `test_job_dedup.py`'s fixture style), assert the total query count for the request doesn't grow linearly with N (fixed small count, or explicit upper bound independent of N — pick whichever the existing test file's style supports, do not hardcode a exact count that's fragile to unrelated future changes elsewhere in the route).
- [ ] **Step 7:** Run `test_jobs_search_route.py` (full file) + `test_job_dedup.py`, expect GREEN, no regressions vs. existing tests in either file.
- [ ] **Step 8:** Commit:
  ```bash
  git add app/core/job_dedup.py app/api/jobs.py tests/test_job_dedup.py tests/test_jobs_search_route.py
  git commit -m "perf(backend): batch resolve_canonical/count_sources in job search"
  ```

---

### Task 3: Rewire `export_jobs`

**Files:**
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_jobs_export_route.py`

- [ ] **Step 1:** Read `export_jobs` (current exact code) and `test_jobs_export_route.py` (existing coverage — find whether missing-id-skipped and duplicate-collapse are already tested; extend rather than duplicate if so).
- [ ] **Step 2:** Rewrite the id-resolution loop: one `db.scalars(select(Job).where(Job.id.in_(payload.job_ids)))` call, build an `id -> Job` map, then one `resolve_canonical_batch(db, list(map.values()))` call; iterate `payload.job_ids` in order, looking up each in the fetched map (skip if absent — preserves "skip missing ids"), resolving via the batch result, collapsing to unique canonicals in first-appearance order exactly as today.
- [ ] **Step 3:** Add a query-count regression test to `test_jobs_export_route.py` mirroring Task 2 Step 6's approach, scaled to export's request shape (multiple `job_ids`, some resolving to the same canonical, one missing/nonexistent id to confirm the skip behavior still works post-rewrite).
- [ ] **Step 4:** Run `test_jobs_export_route.py`, expect GREEN, no regressions.
- [ ] **Step 5:** Commit:
  ```bash
  git add app/api/jobs.py tests/test_jobs_export_route.py
  git commit -m "perf(backend): batch job lookup + resolve_canonical in job export"
  ```

---

### Task 4: Full backend-suite verification

- [ ] Run `python -m pytest -q` from `backend/` — expect all pass, no regressions (baseline before this spec: 569 passed/2 skipped, per `.superpowers/sdd/progress.md`).
- [ ] Commit nothing (verification-only) — if anything fails, fix forward in a new commit.
