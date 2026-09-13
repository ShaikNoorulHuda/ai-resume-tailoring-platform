# Phase 6 Spec 3: Timezone-Aware DateTime — Implementation Plan

**Goal:** Every model's DateTime columns round-trip as tz-aware UTC in Python, so all 14 existing `.isoformat()` serialization sites start emitting a correct `+00:00`-suffixed string. Design: `docs/superpowers/specs/2026-09-13-phase6-timezone-design.md` — no migration, no backfill (neither is needed; see design doc's "Corrected scope").

## Global constraints

- Every model file's `DateTime` import from `sqlalchemy` is replaced by `UTCDateTime` from `app.core.db_types` — column kwargs (`nullable`, `default`, `index`, `onupdate`) stay exactly as they are, only the type changes.
- No migration file. No `alembic upgrade`/`downgrade` test needed (unlike Spec 2's index migration) — the SQL type is unchanged (`impl = DateTime`), so there's nothing for alembic to see or do.

---

### Task 1: `UTCDateTime` type + tests

**Files:** New `backend/app/core/db_types.py`, new `backend/tests/test_db_types.py`.

- [ ] Write `test_db_types.py` first: a bare `TypeDecorator` round-trip test using a minimal throwaway table (or reuse any real model with a `UTCDateTime` column once Task 2 lands — sequence Task 1's test to run standalone via a small ad-hoc SQLAlchemy table/engine so it doesn't depend on Task 2). Cases: tz-aware input round-trips to an equal instant with `tzinfo == timezone.utc`; naive input round-trips with `tzinfo` attached (still UTC, value unchanged); `None` stays `None` both directions.
- [ ] Implement `UTCDateTime` per the design doc.
- [ ] Run the new test file, expect GREEN.
- [ ] Commit: `git add app/core/db_types.py tests/test_db_types.py && git commit -m "feat(backend): add UTCDateTime type for tz-aware datetime round-trips"`

---

### Task 2: Apply `UTCDateTime` across all 12 models

**Files:** `backend/app/models/{audit,job,job_description,job_state,profile,provider_settings,resume,resume_version,token,usage_event,user}.py` (11 files, 12 classes — `token.py` has 2).

- [ ] In each file: replace the `DateTime` import from `sqlalchemy` with `from app.core.db_types import UTCDateTime` (drop `DateTime` from the `sqlalchemy` import line if nothing else in that file still needs it — check each file first, some may use `DateTime` only for these columns), and change every `mapped_column(DateTime, ...)` to `mapped_column(UTCDateTime, ...)`.
- [ ] Add one regression test proving the end-to-end fix closes the real bug: commit a row (any one model, e.g. `User`), refresh it, assert `.isoformat()` on the timestamp ends in `+00:00` (this is the actual frontend-visible symptom from the design doc, not just the type-level round-trip Task 1 already covers).
- [ ] Run the full backend suite (`python -m pytest -q`) — expect all pass, no regressions (baseline: 582 passed/2 skipped per `.superpowers/sdd/progress.md`). Every existing test that reads back a `.created_at`/`.updated_at`/etc. and compares it to something (equality, ordering) must still pass unchanged — tz-aware-vs-tz-aware comparisons behave identically to naive-vs-naive ones when both sides come from the same clock.
- [ ] Commit: `git add app/models/*.py tests/<the new regression test file>` (touch only files actually changed) `&& git commit -m "feat(backend): make all 12 models' DateTime columns tz-aware (UTCDateTime)"`

---

### Task 3: Full backend-suite verification

- [ ] Run `python -m pytest -q` from `backend/` once more standalone (not just as Task 2's last step) — expect all pass, no regressions.
- [ ] Spot-check 2-3 of the 14 `.isoformat()` call sites end-to-end via their existing route-level tests (e.g. a `test_jobs_search_route.py` or `test_job_states_route.py` assertion on a returned `first_seen_at`/`last_seen_at` string) — if none already assert on the exact string shape, add one assertion (not a new test file) proving the route-level response now carries a `+00:00`-suffixed timestamp, closing the loop from "the type works" to "the actual API response the frontend consumes is fixed."
- [ ] Commit only if Step 2 added assertions; otherwise verification-only, no commit.
