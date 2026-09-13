# Phase 6 Spec 4: Structured Logging + E2E Coverage — Implementation Plan

Design: `docs/superpowers/specs/2026-09-13-phase6-logging-e2e-design.md`. Two independent parts — Part 1 (logging, backend-only, small) lands and is verified first; Part 2 (E2E) only starts once Part 1 is committed, and its own Task 1 (environment feasibility check) gates whether the rest of Part 2 proceeds as designed or is scoped down.

## Part 1 — Structured logging

### Task 1: `logging_config.py` + tests

- [ ] Write `tests/test_logging_config.py` first (RED): `JsonFormatter` on a manually-built `LogRecord` produces parseable JSON with `timestamp`/`level`/`logger`/`message`/`request_id` keys; a record with `exc_info` set adds an `exception` key with `type`/`message`/`traceback`; a record without `exc_info` has no `exception` key. `RequestIdFilter` stamps `record.request_id` from `request_id_var` (set via `contextvars.Token`), `None` when unset.
- [ ] Implement `app/core/logging_config.py` (`JsonFormatter`, `RequestIdFilter`, `request_id_var`, `configure_logging()`) per the design doc.
- [ ] Run the new test file, GREEN.
- [ ] Commit: `git add app/core/logging_config.py tests/test_logging_config.py && git commit -m "feat(backend): add structured JSON logging config"`

### Task 2: wire into `main.py` — request-id middleware, access log, and the one log line that matters

- [ ] Read `app/main.py`'s current exception handlers and middleware in full (already read once during design; re-verify unchanged).
- [ ] Extend `tests/test_app_wiring.py` (RED): triggering the catch-all `Exception` handler (there's likely already a test forcing an unhandled exception for the 500-response-shape assertion — find it, extend it) now also asserts, via `caplog.at_level(logging.ERROR)`, that one record was logged with a populated `exc_info`. A second assertion (existing or new, whichever fits without duplicating) confirms every response — success or error — carries an `X-Request-ID` header.
- [ ] Implement: call `configure_logging()` at module level in `app/main.py` before `app = FastAPI(...)`; add the `request_context` middleware (registered before `security_headers`); add `logger.error("Unhandled exception", exc_info=exc)` to `unhandled_exception_handler`.
- [ ] Run `tests/test_app_wiring.py`, GREEN.
- [ ] Run the full backend suite (`python -m pytest -q` from `backend/`) — expect all pass, no regressions (baseline: 587 passed/2 skipped).
- [ ] Commit: `git add app/main.py tests/test_app_wiring.py && git commit -m "feat(backend): request-id correlation + log unhandled exceptions"`

### Task 3: full-suite verification + final review (Part 1)

- [ ] `python -m pytest -q` standalone re-run, GREEN, no regressions.
- [ ] Run `/code-review` on Part 1's commit range, fix any findings, before starting Part 2.

---

## Part 2 — Playwright E2E

### Task 1: feasibility check (gates the rest of Part 2)

- [ ] From `frontend/`: `npm install -D @playwright/test`, then `npx playwright install chromium` (chromium only, per design doc). Confirm the download completes in this environment (network + disk) within a reasonable time.
- [ ] Confirm `uvicorn app.main:app` actually starts cleanly against a throwaway `DATABASE_URL` (alembic head applied fresh) and `npm run build && npm run start` completes for the frontend, both reachable over HTTP from this environment (no sandbox/firewall surprise blocking localhost-to-localhost).
- [ ] **If infeasible** (browser install blocked, servers can't be reached from this sandbox, or another hard blocker): stop, report exactly what failed, and fall back to writing the spec files + config uncommitted-but-documented (or downscope per what's actually blocked) rather than claiming a passing E2E suite that was never actually run. **If feasible:** continue to Task 2.

### Task 2: fake providers, gated by `E2E_FAKE_PROVIDERS`

- [ ] Add `Settings.E2E_FAKE_PROVIDERS: bool = False` to `app/config.py`.
- [ ] Add `app/core/fake_providers.py` (`FakeJobProvider`, `FakeLLMProvider`, matching the real providers' ABCs, canned-but-realistic responses — mirror `tests/test_jobs_search_route.py`'s `FakeJobProvider` shape).
- [ ] Wire into `get_job_provider`/`get_llm_provider`: early-return the fake instance when `settings.E2E_FAKE_PROVIDERS` is true, before any of the existing provider-selection logic.
- [ ] Add a backend test proving `E2E_FAKE_PROVIDERS=true` actually short-circuits to the fake (not a full E2E test — a unit-level dependency-resolution check).
- [ ] Run full backend suite, GREEN, no regressions. Commit.

### Task 3: Playwright config + auth setup

- [ ] `frontend/playwright.config.ts` per the design doc (two-entry `webServer`, `chromium`-only project, `baseURL`).
- [ ] `frontend/e2e/auth.setup.ts`: registers a fresh test user, saves storage state.
- [ ] `frontend/package.json`: `"test:e2e"` script. `.gitignore`: `playwright-report/`, `test-results/`, `backend/e2e.db`.
- [ ] Smoke-run just the setup project (`npx playwright test --project=setup` or equivalent) to confirm both webServers boot and the register flow actually completes against the real (fake-provider-backed) backend.

### Task 4: the two journey specs

- [ ] `frontend/e2e/job-search-export.spec.ts` — search → save → export → assert a valid `.xlsx` response.
- [ ] `frontend/e2e/resume-tailor.spec.ts` — upload a fixture resume → open a job → match/tailor → assert a tailored version appears.
- [ ] Run both (`npm run test:e2e` from `frontend/`), confirm actually GREEN against the real running stack — not just "written," run.
- [ ] Commit: `git add frontend/playwright.config.ts frontend/e2e/ frontend/package.json frontend/package-lock.json frontend/.gitignore && git commit -m "test(frontend): add Playwright E2E for search/export and resume-tailor journeys"`

### Task 5: final review (Part 2)

- [ ] Run `/code-review` on Part 2's commit range, fix any findings.
