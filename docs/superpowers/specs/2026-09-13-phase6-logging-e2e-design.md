# Phase 6 Spec 4: Structured Logging + E2E Coverage — Design

Last spec of Phase 6 (the last phase). Priority order flagged this area as needing human decisions rather than a pure investigate-and-fix like Specs 2/3 — two questions were put to the user directly:

- **Logging strategy:** structured JSON to stdout, request-id correlation middleware, no new dependency. *(chosen)*
- **Test-coverage scope:** full E2E via Playwright for critical journeys (login→search→export, upload→tailor), on top of whatever backend gaps surface. *(chosen)*

## Part 1 — Structured logging

### Current state (verified by reading `app/main.py` and every `logger.*` call site)

No logging configuration exists anywhere — no `basicConfig`, no handler, no formatter. Only 3 files call `logger.warning(...)` (the `record_event`-failed paths in `jobs.py`/`resume.py`/`job_descriptions.py`), all already passing `exc_info=True`. Python's handler-of-last-resort writes these to stderr with no timestamp, no structure, no request correlation.

**The one finding that actually matters:** `app/main.py`'s catch-all `unhandled_exception_handler` (`@app.exception_handler(Exception)`) returns a generic 500 and **logs nothing at all** — the single place a real, unanticipated server error occurs is currently silent. Every other exception handler (`HTTPException`, `RequestValidationError`, `RateLimitExceeded`, `ProviderDisabledError`) is an *expected* control-flow path (a 4xx/503/429) and doesn't need logging; only the catch-all does.

### Design

New `app/core/logging_config.py`:
- `RequestIdFilter` (a `logging.Filter`) reads a `contextvars.ContextVar[str | None]` (`request_id_var`, also defined here) and stamps `record.request_id`.
- `JsonFormatter` (a `logging.Formatter` subclass): one JSON object per line — `timestamp` (UTC ISO8601, via `datetime.now(timezone.utc).isoformat()`), `level`, `logger`, `message`, `request_id` (`null` when unset), and `exception` (`{"type", "message", "traceback"}`, via `self.formatException`) only when `record.exc_info` is set. Stdlib only (`json`, `logging`, `datetime`, `contextvars`) — no new dependency, per the chosen option.
- `configure_logging()`: `logging.config.dictConfig` wiring a single `StreamHandler(sys.stdout)` with `JsonFormatter` + `RequestIdFilter` onto the root logger at `INFO`. Called once at `app/main.py` import time, before the `FastAPI()` app is constructed (so every subsequent `logging.getLogger(__name__).warning(...)` call anywhere in the app picks it up automatically — no per-file changes needed beyond this one call).

`app/main.py` changes:
- New `@app.middleware("http")` `request_context` (added alongside the existing `security_headers` middleware, before it in registration order so the request id exists for anything security_headers' own downstream call_next chain might log): reads `X-Request-ID` from the incoming request if present, else `uuid.uuid4()`; sets `request_id_var` for the duration of the request (via `contextvars.Token`-scoped set/reset, not a bare global); logs one INFO access-log line per request (`method`, `path`, `status_code`, `duration_ms`); sets `X-Request-ID` on the response so the frontend/caller can correlate a failure back to a log line.
- `unhandled_exception_handler` gains the one line that actually matters: `logger.error("Unhandled exception", exc_info=exc)` before building the 500 response.

### Non-goals

No log shipping/aggregation (no destination exists yet — stdout is correct for "whatever eventually runs this container captures it," per the chosen option). No change to the 3 existing `logger.warning` call sites' logic, only their output format (automatic, via `configure_logging`). No frontend logging changes (out of scope, backend-only per every prior Phase 6 spec).

## Part 2 — Playwright E2E

### Current state

Frontend: 8 Vitest pure-function test files (`src/lib/*.test.ts`), zero component tests, zero E2E, no Playwright installed anywhere in the repo. Backend: `frontend/src/lib/api.ts` talks to `BACKEND_URL` (default `http://localhost:8000`) — dev is `uvicorn app.main:app` (backend) + `next dev` (frontend), no existing docs or scripts wiring the two together.

### The one real design decision this part needs: how E2E talks to external providers

Real E2E (a browser driving the actual running app over HTTP, not an in-process test client) can't use FastAPI's `dependency_overrides` — that only works when the ASGI app is imported in-process, and a real E2E run starts `uvicorn` as its own subprocess for the browser to hit. Two real options: point at real Adzuna/Anthropic sandbox credentials (none available in this session, and even if they were, tying every E2E run to paid third-party APIs and their rate limits/flakiness is a bad default), or add a narrow, explicitly-gated fake-provider mode. Going with the latter:

- New `app/core/fake_providers.py`: `FakeJobProvider`/`FakeLLMProvider`, same interfaces as `AdzunaProvider`/`AnthropicProvider` (`JobProvider`/`LLMProvider` ABCs), returning small canned-but-realistic responses (mirrors the `FakeJobProvider` pattern already used throughout the pytest suite, e.g. `tests/test_jobs_search_route.py`).
- `app/core/job_provider.get_job_provider` / `app/core/llm_provider.get_llm_provider`: at the top, if `settings.E2E_FAKE_PROVIDERS` is true, return the fake instance instead of the real provider-selection logic below — everything else in each function is untouched.
- New `Settings.E2E_FAKE_PROVIDERS: bool = False` in `app/config.py` — defaults off, so this can never accidentally activate outside an explicit opt-in. Playwright's own webServer config sets `E2E_FAKE_PROVIDERS=true` (and a scratch `DATABASE_URL`) only for the backend process it starts for E2E, never for a normal dev/prod run.

### Design

- `frontend/playwright.config.ts`: `webServer` array with two entries — backend (`uvicorn app.main:app --port 8000` run from `../backend`, env `DATABASE_URL=sqlite:///./e2e.db`, `E2E_FAKE_PROVIDERS=true`, a throwaway `JWT_SECRET`) and frontend (`npm run build && npm run start` — E2E against a production build, not `next dev`, to catch build-time issues dev mode papers over); `baseURL: http://localhost:3000`; `testDir: "e2e"`; single `chromium` project (not the full cross-browser matrix — this app has no browser-specific surface, and installing 3 browser engines is a heavy, slow default for a first pass).
- `frontend/e2e/auth.setup.ts`: a Playwright setup project that registers a fresh test user once and saves storage state (cookie-based auth, matching this app's actual auth model) — every spec reuses it via `test.use({ storageState: ... })` instead of registering/logging in per-test.
- `frontend/e2e/job-search-export.spec.ts`: register → search jobs (hits `FakeJobProvider`, deterministic results) → save a job → export → assert the download response is a valid `.xlsx` (content-type + non-empty body; not a full spreadsheet-content assertion, that's already covered by `test_job_export.py`'s unit tests on the backend).
- `frontend/e2e/resume-tailor.spec.ts`: login (reuses setup's storage state) → upload a resume (a tiny fixture PDF checked into `e2e/fixtures/`) → open a job → trigger match/tailor (hits `FakeLLMProvider`, deterministic analysis) → assert a tailored resume version appears.
- `frontend/package.json`: new `"test:e2e": "playwright test"` script; `@playwright/test` as a devDependency; `.gitignore` additions for `playwright-report/`, `test-results/`, and the scratch `backend/e2e.db`.

### Non-goals

No CI wiring (no CI config exists in this repo to hook into — out of scope, a human decision for later). No cross-browser matrix (chromium only, justified above). No visual/screenshot regression testing. No additional Vitest component tests (the chosen option was E2E, not component tests — component-level gaps stay a known, documented gap, not silently expanded into this spec). No admin-dashboard E2E coverage (Phase 5's own scope, already covered by backend route tests; the 2 journeys named in the chosen option — search/export and upload/tailor — are the user-facing core loop this spec targets).

## Testing

**Logging:** `tests/test_logging_config.py` — `JsonFormatter` produces valid, parseable JSON with the right fields (with and without `exc_info`); `RequestIdFilter` stamps whatever `request_id_var` currently holds, `null` when unset. `tests/test_app_wiring.py` extended: the catch-all handler test asserts (via `caplog`) that triggering an unhandled exception logs one ERROR record with `exc_info` populated; a new assertion confirms every response carries an `X-Request-ID` header.

**E2E:** the 2 spec files themselves are the tests — run via `npx playwright test` from `frontend/`, not `pytest`. Each assumed to be run manually/on-demand in this environment (no CI to wire into per the non-goals above); this design doc records how to run them (`npm run test:e2e` from `frontend/`) for whoever runs them next.
