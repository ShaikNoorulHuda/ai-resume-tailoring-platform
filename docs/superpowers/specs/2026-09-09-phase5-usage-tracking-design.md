# Phase 5 Spec 1: Usage Tracking Foundation — Design

## Context

Phase 5 ("Admin") per [[career_intel_master_prompt]]'s §65 and the 6-phase build order. Phases 1-4 (Foundation, Resume Engine, Job Engine, Export) are done and merged. Phase 5 is decomposed into 4 specs, confirmed during brainstorming (2026-09-09):

1. **Usage tracking foundation** (this spec) — no UI; makes real numbers exist.
2. User management — extend the existing read-only admin users list into enable/disable/delete/role-change.
3. Provider & AI configuration — DB-backed enable/disable for the one JobProvider/LLMProvider, AI settings.
4. Admin dashboard + audit log + analytics — reads from what 1-3 built.

This spec goes first because Specs 3 and 4 both need real request/error counts to show, and nothing today records a job search, a job export, or an LLM completion anywhere.

Phase 1 already built more of the Admin foundation than expected: `User.role`/`is_active`/`last_login_at`, `require_role(ADMIN)` dependency, a read-only `GET /api/admin/users`, a role-gated `/admin` frontend shell, and an `AuditLog` model/migration already written to on register/login/password_change. This spec does not touch any of that — it's a separate concern (AuditLog records *admin-relevant actions*; `usage_events`, below, records *volume/health* for dashboard metrics and provider status).

**Scope, locked in during brainstorming:**
- Provider management stays minimal: no abstract multi-provider registry. There is exactly one JobProvider (Adzuna) and one LLMProvider (Anthropic) implemented today; Spec 3 will show real health/request-count stats for those two, sourced from this spec's `usage_events` table. A registry gets built if and when a second provider of either kind actually exists.
- `usage_events` only covers things nothing persists today: job searches, job exports, LLM requests. Resume uploads (`Resume` rows), resumes generated (`ResumeVersion` rows), and total/active/new users (`User.created_at`/`last_login_at`) are already countable from existing tables — Spec 4's dashboard queries those directly rather than duplicating them as events.
- Token counts are deferred. `AnthropicProvider.complete()` (`app/core/llm_provider.py`) currently discards the SDK response's `usage` field, returning only the completion text. Master prompt §33 says "Tokens where available" — this spec records `success`/`failure` + latency for LLM requests only; `meta.tokens_used` stays `null` until a later spec changes `complete()`'s return shape (a breaking change across all 3 current callers, out of scope here).

**Explicitly out of scope:**
- Any admin-facing UI (no route, no page) — this spec is instrumentation only. Specs 3/4 consume the table.
- Token/cost tracking (see above).
- Retrying, alerting, or reacting to failures — this spec only records them.

## Data model

New table, migration `0009_usage_events.py`:

```python
class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # "llm_request" | "job_search" | "job_export"
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)  # "anthropic" | "adzuna"
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
```

Shape mirrors `AuditLog` (`app/models/audit.py`) deliberately — same id/user_id/JSON-meta/created_at pattern, so anyone who already understands `AuditLog` reads this immediately. `user_id` nullable for the same reason `AuditLog.user_id` is (defensive; every instrumented call site today is inside an authenticated route, so in practice it's always set).

Indexes: `(event_type, created_at)` composite (Spec 4's dashboard queries "how many of X since Y") and `user_id` alone (Spec 2's per-user usage summary). Migration must avoid `op.create_foreign_key` in a way that breaks SQLite (the lesson from Phase 3's migration `0007` — use `batch_alter_table` or declare the FK inline on `create_table`, verified by round-tripping the migration against SQLite in the test, not just `Base.metadata.create_all()`).

`meta` JSON shape by `event_type` (loosely typed — this is diagnostic data, not something queried by field):
- `llm_request`: `{"latency_ms": int, "error": str | None}` — `error` is the exception message, truncated to a bounded length (reuse the same truncation instinct as Phase 4's XLSX cell limit — cap at e.g. 500 chars so a giant stack trace never bloats a row).
- `job_search`: `{"result_count": int, "query": str | None}` — `query` is the search keywords/title only (short, human-scannable in Spec 4's audit-adjacent views), not the full filter object.
- `job_export`: `{"job_count": int}`.

## Backend module

**`app/core/usage_tracking.py`** — pure module, no FastAPI imports, mirrors `job_state.py`'s shape:

```python
def record_event(
    db: Session, *, user_id: str | None, event_type: str, provider: str | None = None,
    success: bool = True, meta: dict | None = None,
) -> UsageEvent:
    event = UsageEvent(user_id=user_id, event_type=event_type, provider=provider, success=success, meta=meta)
    db.add(event)
    return event
```

No commit inside `record_event` — same convention as `job_state.py`/`job_dedup.py`: the caller's existing transaction (the route's own `db.commit()` at the end of the request) covers it. This means a tracking-only failure (e.g. a `meta` dict that somehow isn't JSON-serializable) surfaces at commit time, not at `record_event` call time — the fail-safe wrapping below is still needed around the *call site*, not this function.

**Fail-safe call-site pattern.** Every one of the 5 instrumented call sites wraps its `record_event` call (and, where relevant, the timing) in a `try/except Exception` that logs (`logging.getLogger(__name__).warning(...)`) and swallows — a bug in tracking code must never turn into a 500 on the user's actual resume tailoring / job search / export. This is the one piece of genuinely new logic repeated 5 times; small enough not to need its own abstraction beyond a documented pattern (a helper that wraps "do the real thing, time it, record it, never let recording fail the real thing" was considered and rejected — the real thing's success/failure *is* what's being recorded, so the timing/`try` boundaries differ per call site and a generic wrapper would obscure more than it saves).

## Instrumented call sites

1. **`app/core/tailoring.py`** — around the existing `llm_provider.complete(...)` call for resume tailoring. Records `event_type="llm_request", provider="anthropic"`, `success=True` and `meta={"latency_ms": ..., "error": None}` on success; on the provider raising, records `success=False, meta={"latency_ms": ..., "error": <truncated str(exc)>}` in an `except` that re-raises afterward (tracking observes, never suppresses, the real error).
2. **`app/core/jd_analysis.py`** — same pattern, around the JD-analysis LLM call.
3. **`app/core/ats_score.py`** — same pattern, around the ATS-scoring LLM call.
4. **`app/api/jobs.py`, `search_jobs`** — around the existing `job_provider.search_jobs(...)` call. Records `event_type="job_search", provider="adzuna"`, `success` per whether the provider call raised, `meta={"result_count": len(...), "query": params.what}` (or `None` query field if the search was profile-based with no free-text `what`).
5. **`app/api/jobs.py`, the `POST /export` route** (Phase 4) — after `build_export_workbook` succeeds, records `event_type="job_export", provider=None, success=True, meta={"job_count": len(jobs)}`. No provider is involved here, so `provider` stays `None` — exports don't call Adzuna or Anthropic.

All 5 sites: `record_event(db, user_id=current_user.id, ...)` — `current_user` is already in scope at every one of them (all are inside `Depends(get_current_user)`-protected routes/functions that receive the user).

## Error handling

- A `record_event` call that itself throws (malformed `meta`, DB session issue) is caught by the call-site `try/except` and logged — never propagates.
- The real operation's own success/failure path is unchanged — instrumentation is added around existing code, not interleaved into its control flow. A provider exception still propagates to the route's existing error handling exactly as it does today; the only change is that it's now also recorded before re-raising.

## Testing

- `test_usage_tracking.py`: `record_event` creates a row with the given fields; `meta=None` round-trips as `None` (not an empty dict); two events with different `event_type` values are independently queryable.
- Migration test: round-trip `0009_usage_events` against a real SQLite file (not `Base.metadata.create_all()`) — apply, insert a row via raw SQL matching the table shape, downgrade if the migration defines one, matching the verification rigor from Phase 3's migration-0007 postmortem.
- One test per instrumented call site (5 total), each in that call site's existing test file: a successful call produces exactly one new `usage_events` row with the expected `event_type`/`provider`/`success=True`/`meta` shape; a call where the underlying provider raises produces one row with `success=False` and a non-empty `meta["error"]`, and confirms the original exception/HTTP error response is unchanged from today's behavior (i.e. instrumentation is provably invisible to the caller on both paths).
- A test asserting that a `record_event` failure (monkeypatched to raise) does not prevent the wrapping route from returning its normal success response — proves the fail-safe wrapping actually works, not just that it's present in the code.
