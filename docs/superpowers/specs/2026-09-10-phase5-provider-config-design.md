# Phase 5 Spec 3: Provider & AI Configuration — Design

## Context

Phase 5 ("Admin") per [[career_intel_master_prompt]]'s §31 (Job Provider Management) and §32
(LLM Management), decomposed into 4 specs during brainstorming (2026-09-09, recorded in
Spec 1's design doc):

1. Usage tracking foundation — done, merged.
2. User management — done, mid-review.
3. **Provider & AI configuration** (this spec).
4. Admin dashboard + audit log + analytics — reads from what 1-3 built.

This spec goes before Spec 4 because the dashboard's provider-health panel needs real
enable/disable state and request-count stats to show.

**What exists today:** exactly one `JobProvider` (`AdzunaProvider`, `app/core/job_provider.py`)
and one `LLMProvider` (`AnthropicProvider`, `app/core/llm_provider.py`), each a lazily-built
module-level singleton behind a `get_job_provider`/`get_llm_provider` FastAPI dependency.
Neither has any enable/disable switch, any DB-backed config, or a "test" action. Spec 1's
`usage_events` table already records every job search, job export, and LLM request with
`provider`, `success`, and (on failure) `meta.error` — this spec reads that table rather than
duplicating it.

**Scope, locked in:**
- No abstract multi-provider registry (per Spec 1's note — a registry gets built if/when a
  second provider of either kind actually exists). This spec adds a DB-backed on/off switch
  and, for the LLM provider only, editable settings for the exact two providers that exist.
- §31's "Job Provider Management" lists only Enable/Disable/Test/status-viewing for job
  providers — no settings fields. §32's "Provider, Model, Temperature, Maximum tokens, Retry
  count, Timeout" settings block applies to the LLM provider only.
- §31's example table (`Indeed Connected`, `Glassdoor Connected`, `LinkedIn Not configured`,
  `Adzuna Connected`) is illustrative of a multi-provider future, not a requirement to fake
  three providers that don't exist. This spec's provider list has exactly two rows: Adzuna
  (job) and Anthropic (LLM).
- API keys stay in `.env`/`Settings` (`ANTHROPIC_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`)
  — never written to the DB, never returned by any admin route. "Connected" vs. "Not
  configured" is derived from whether the relevant env var(s) are non-empty, not stored.

**Explicitly out of scope:**
- OpenAI/Gemini/other LLM providers — §32 says the *architecture* should support them
  (already true: `LLMProvider` is an ABC), not that this spec implements them.
- Retry/backoff *inside* the normal request path beyond what's specified below (LLM retry
  count) — job search/export requests are not retried.
- Any change to the dashboard itself (Spec 4).

## Data model

New table, migration `0010_provider_settings.py`. Exactly two seed rows, matching the "one
JobProvider/one LLMProvider" scope — keyed by a fixed string id rather than a UUID, since the
set of rows is closed and known, and every route addresses a provider by that same name:

```python
class ProviderSettings(Base):
    __tablename__ = "provider_settings"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # "adzuna" | "anthropic"
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # "job" | "llm"
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
```

Migration's `upgrade()` only creates the table — no seed-data insert. This repo's test suite
builds its DB via `Base.metadata.create_all()` (`tests/conftest.py`), not by running Alembic
migrations, so a migration-only seed would silently not exist in any test DB. Instead, a new
`app/core/provider_settings.py` module owns a `get_or_create(db, id, kind) -> ProviderSettings`
helper — reads the row, and if missing, creates it in-session with `enabled=True, config=None`
(not committed by the helper itself, same add-without-committing convention as
`record_event`/`_upsert_one`) and returns it. Every read/write path (the enable-check in
`get_job_provider`/`get_llm_provider`, and every `admin_providers.py` route) goes through
this helper rather than a bare `db.get()`, so the two rows self-heal into existence on first
use in prod, in a fresh test DB, and after a manual row deletion alike — one source of truth
for "what does a not-yet-configured provider look like" instead of a migration-time snapshot
that can drift from the code's actual defaults.

`config`'s `null` fields (or a missing `config` entirely, on a freshly-created row) mean "use
the code-level default" (`settings.ANTHROPIC_MODEL`, no temperature override, no cap, no
extra timeout override) — so a freshly-migrated DB behaves identically to today, and the
admin UI only needs to *override* what it explicitly sets.

## Enforcement: enable/disable and config actually take effect

`get_job_provider`/`get_llm_provider` currently build one process-lifetime singleton with no
DB access, so an admin's disable/config change must be checked per-request, not baked into
that singleton. Both functions become dependencies that also take `db: Session = Depends(get_db)`:

- **Enable check** (both): `provider_settings.get_or_create(db, "<name>", "<kind>")`. If the
  row's `enabled` is `False`, raise a new `ProviderDisabledError` (job) / reuse pattern for
  LLM — caught at the route layer and turned into `503 Service Unavailable` with a clean
  message, the same shape every other provider failure already uses (`JobProviderError` →
  the route's existing `except JobProviderError` block).
- **Config application** (LLM only): all five settings are applied at *construction*, not
  per-call — `AnthropicProvider.__init__` gains `temperature: float | None = None,
  max_tokens_cap: int | None = None, retry_count: int = 0, timeout_seconds: float | None =
  None` keyword params (alongside the existing `api_key`, `model`). `complete()`'s signature
  is unchanged, so neither call site (`jd_analysis.py`, `tailoring.py`) needs to change at
  all — they keep asking for their own `max_tokens` and get the admin's settings applied
  underneath transparently. `get_llm_provider` reads `config.model` (falls back to
  `settings.ANTHROPIC_MODEL`), `config.timeout_seconds` (falls back to the SDK default,
  passed to `AsyncAnthropic(timeout=...)` only when set), and reconstructs the singleton
  whenever the DB config's `updated_at` is newer than what the cached instance was built
  from (a cheap `updated_at` comparison next to the existing lazy-init check, not a rebuild
  on every request) — this is the one place the "lazy singleton, built once" pattern must
  change, since admin edits need to take effect without a process restart.
  - `config.temperature`, when set, is passed as `temperature=` on every
    `messages.create(...)` call; when `None`, the kwarg is omitted entirely so the Anthropic
    API's own default applies (matches today's behavior exactly).
  - `config.max_tokens_cap`, when set, clamps the caller-supplied `max_tokens` down (`min(
    requested, cap)`) inside `complete()` — never raises it, since call sites already tune
    `max_tokens` per task (2048 for JD analysis, 4096 for tailoring) and a cap should only
    ever tighten that, not silently grant more than the code asked for.
  - `config.retry_count`, when > 0, wraps the single `self._client.messages.create(...)`
    call in an immediate retry loop (no backoff — these are synchronous, user-facing HTTP
    requests already inside a request/response cycle; a backoff would just make the caller's
    request hang longer for no benefit) up to that many extra attempts, re-raising the last
    exception if every attempt fails. Every attempt (not just the first) is instrumented the
    same way the current single attempt is — no double-counting `UsageEvent` rows added by
    this spec; the existing single success/failure event per logical request stays as-is.
- Job provider (Adzuna) has no per-call config fields to apply — `enabled` is the only knob.

## API routes

New file `app/api/admin_providers.py` (own router, same split as `job_states.py` vs.
`jobs.py`), registered in `main.py` at the same `/api/admin` prefix as `admin.py`'s existing
router, all three routes gated by `require_role(ADMIN)` (mutations also `require_csrf_header`,
matching every other admin route):

- **`GET /api/admin/providers`** — returns both rows:
  ```json
  {"data": [
    {"id": "adzuna", "kind": "job", "enabled": true, "connected": true, "config": null,
     "request_count_24h": 42, "error_count_24h": 1, "last_success_at": "...", "last_error": "...", "last_error_at": "..."},
    {"id": "anthropic", "kind": "llm", "enabled": true, "connected": true,
     "config": {"model": "claude-haiku-4-5-20251001", "temperature": null, "max_tokens_cap": null, "retry_count": 0, "timeout_seconds": null},
     "request_count_24h": 130, "error_count_24h": 0, "last_success_at": "...", "last_error": null, "last_error_at": null}
  ], "error": null}
  ```
  - `connected` = the relevant env var(s) are non-empty (`ADZUNA_APP_ID` and `ADZUNA_APP_KEY`
    both set; `ANTHROPIC_API_KEY` set) — independent of `enabled`, matching §31's distinction
    between a provider that's configured at all vs. one an admin has toggled off.
  - `config.model`'s effective value (falling back to `settings.ANTHROPIC_MODEL` when the
    stored field is `null`) is what's returned, not the raw possibly-null DB value — the
    admin UI should show what's actually in effect.
  - `request_count_24h`/`error_count_24h`/`last_success_at`/`last_error*` are `usage_events`
    aggregates: `provider == id`, `created_at >= utcnow() - 24h` for the counts (unbounded
    window would grow meaninglessly as history accumulates); `last_success_at` = max
    `created_at` where `success=True` with no time bound (a provider that hasn't been used
    in the last 24h should still show *when* it last worked, not go blank); `last_error`/
    `last_error_at` = the most recent `success=False` row's `meta.error` (already populated
    by every existing failure-path `record_event` call) and its `created_at`, unbounded too.
- **`PATCH /api/admin/providers/{id}`** — body `AdminProviderUpdate`:
  ```python
  class AdminProviderUpdate(BaseModel):
      enabled: bool | None = None
      model: str | None = None
      temperature: float | None = None
      max_tokens_cap: int | None = None
      retry_count: int | None = None
      timeout_seconds: float | None = None
      # at least one field required, same @model_validator pattern as AdminUserUpdate
  ```
  404 if `id` isn't `"adzuna"`/`"anthropic"`. The five config fields are silently ignored
  (not a 422 — an admin flipping just `enabled` on Adzuna shouldn't need to know it has no
  config) when `id == "adzuna"`, since job-provider config has no schema per §31. Writes an
  `AuditLog` row (`action="admin_provider_update"`, `target_type="provider"`, `target_id=id`,
  `meta=<changed fields, from/to>`) same convention as `update_user`. Sets
  `updated_by_user_id = current_user.id`.
- **`POST /api/admin/providers/{id}/test`** — makes one real, minimal call through the actual
  provider (not a mock): Adzuna gets a `search()` with `keywords="test", results_per_page=1,
  country="gb", page=1`; Anthropic gets a `complete()` with a short fixed system/user prompt
  and `max_tokens=8`. Bypasses the `enabled` check (an admin must be able to test a disabled
  provider to decide whether to re-enable it) but goes through the same client construction
  as the real path, so it also exercises the current DB config. Records a `UsageEvent`
  (`event_type="provider_test"`, `provider=id`, `success`, `meta={"latency_ms": ..., "error":
  ... if failed}`) — a new `event_type` value, additive to the existing
  `"llm_request"|"job_search"|"job_export"` set (no schema constraint on that column, just a
  documented convention in `usage_event.py`'s docstring, updated here). Returns
  `{"data": {"success": bool, "latency_ms": int, "error": str | null}, "error": null}`
  regardless of whether the underlying call succeeded (the *test* succeeded in the HTTP sense
  either way; only the reported `success` field reflects the provider call's outcome) —
  matches `GET .../match`'s existing pattern of a 200 response whose body carries a
  provider-level failure rather than propagating it as an HTTP error, since "the test failed"
  is exactly the information this endpoint exists to report, not an exceptional condition.

## Frontend

New `/admin/providers` page (server component, same `serverGet` + client-table pattern as
`/admin`), and a small tab/segmented-nav added to both `/admin` and `/admin/providers` so an
admin can move between Users and Providers (today `/admin` is a single page with no
sub-navigation — this spec adds the first second page under it, so the switcher is new).

- `ProviderCard` (one per provider): shows id/kind, a connected/not-configured badge, an
  enabled/disabled toggle switch (optimistic, same error-banner-on-failure pattern
  `AdminUsersTable` uses — not the silent-revert this spec's own whole-branch review already
  flagged as a defect in Spec 2, so this spec's component gets it right from the start), the
  24h request/error counts, last success/error timestamps, and (Anthropic only) an editable
  settings form for model/temperature/max_tokens_cap/retry_count/timeout_seconds with a
  Save button.
- A "Test" button per card triggers `POST .../test` and shows the result (success/failure +
  latency) inline for a few seconds — no persistent state needed beyond the request/response.
- Proxy routes: `frontend/src/app/api/admin/providers/route.ts` (GET),
  `frontend/src/app/api/admin/providers/[id]/route.ts` (PATCH),
  `frontend/src/app/api/admin/providers/[id]/test/route.ts` (POST) — all thin
  `proxyToBackend` wrappers with `{csrf: true}` on the mutating ones, same as the existing
  admin-users proxy routes.
- `Sidebar.tsx`'s single "Admin Portal" link still points at `/admin`; the Users/Providers
  switcher lives inside the admin section itself, not the main sidebar.

## Testing

Backend: existing route tests (`test_jobs_search_route.py`, `test_jobs_match_route.py`,
`test_job_description_analyze_route.py`, `test_job_description_tailor_route.py`) each define
their own local `FakeJobProvider`/`FakeLLMProvider` and fully override
`get_job_provider`/`get_llm_provider` via `app.dependency_overrides` — since an override
replaces the whole dependency callable, the enable-check this spec adds *inside* the real
`get_job_provider`/`get_llm_provider` never runs for those tests, so none of them need to
change. The enable-check itself is tested by leaving the real dependency in place (no
override) with a `provider_settings` row seeded `enabled=False` in the test DB, asserting the
route returns 503 before any real API credential is needed — the check happens first, so no
network call is reachable to make in that path. `admin_providers.py` route tests cover: list
shape (both providers, one disabled), PATCH enable/disable + config fields, PATCH 404 for an
unknown id, PATCH on Adzuna ignoring config fields, test-endpoint success and failure paths
(via a dependency-overridden fake, not a real network call), and that a 24h-window aggregate
excludes an old `usage_events` row.

Frontend: no component-test infra exists in this repo (confirmed — only pure-function `lib`
tests exist, e.g. `adminUserFilters.test.ts`, `jobFilters.test.ts`; `AdminUsersTable` itself
has no test file). `ProviderCard` gets no test file either, same as `AdminUsersTable`/
`AdminUserFilters` — coverage is `npx tsc --noEmit` + `npm run build` + a manual-smoke-check
step in the plan, matching Spec 2's precedent exactly.
