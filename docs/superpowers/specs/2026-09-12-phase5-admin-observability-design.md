# Phase 5 Spec 4: Admin Observability — Design

## Context

Phase 5 ("Admin") per [[career_intel_master_prompt]]. The original 4-spec decomposition
(recorded in Spec 1's design doc) named a single "Spec 4 — Admin dashboard + audit log +
analytics." Re-scoped during this session's brainstorming once the master prompt's §62 admin
nav list (`Overview, Users, Jobs, Providers, AI Configuration, Usage, Analytics, System
Settings, Audit Logs`) was checked against what's actually built:

1. Usage tracking foundation — done, merged.
2. User management — done, merged.
3. Provider & AI configuration — done, merged.
4. **Admin observability** (this spec) — Overview, Usage, Analytics, Audit Logs. All
   read-only views over data Specs 1-3 already write.
5. System configuration (a later spec, not this one) — §55's feature flags, search limits,
   file-size/type limits, announcements. Different concern: *changes* system behavior rather
   than displaying it.

The nav's "Jobs" item has no requirements anywhere else in the master prompt and is not
addressed by this spec.

**What exists today that this spec reads from, unchanged:**
- `usage_events` (Spec 1): `user_id`, `event_type` (`llm_request`/`job_search`/`job_export`/
  `provider_test`), `provider`, `success`, `meta` (JSON), `created_at`.
- `audit_log` (Phase 1, written throughout Specs 2-3): `user_id`, `action`, `target_type`,
  `target_id`, `meta`, `created_at`. Known `action` values in the codebase today:
  `login`, `register`, `password_change`, `account_deactivated`, `admin_user_update`,
  `admin_user_delete`, `admin_provider_update`.
- `users`: `created_at`, `last_login_at`.
- `resumes` (one per user, unique on `user_id`): `uploaded_at`, `updated_at`.
- `resume_versions` (one per tailoring run): `created_at`.
- `jobs`: `first_seen_at`, `last_seen_at` — already set correctly on genuine insert
  (`app/core/job_upsert.py::_upsert_one`), no schema change needed.
- `GET /api/admin/providers` (Spec 3): per-provider `enabled`/`connected`/24h stats — Overview
  reuses this, doesn't requery `usage_events` for provider health itself.

**One small instrumentation change, not otherwise touched:** `search_jobs`'s `record_event`
call (`app/api/jobs.py`) gains `"location": location` in its `meta` alongside the existing
`"query": keywords` — needed for the "most-searched locations" chart. `location` is already a
`JobSearchParams` field, just not previously recorded.

**Explicitly out of scope:**
- System Settings (§55) — a later spec.
- The "Jobs" nav item — undefined elsewhere, not addressed here.
- "Most popular job sources" chart will show 100% Adzuna today (only one job provider exists,
  a locked-in Spec 3 decision) — built anyway per this session's explicit direction, since it
  becomes meaningful the day a second provider exists and costs nothing extra to build now
  (same query shape as every other breakdown chart here).
- Any change to `ProviderCard`/`/admin/providers` (Spec 3, done).

## Backend

New file `app/api/admin_analytics.py` (own router, same one-router-per-concern split as
`admin_providers.py`), registered in `main.py` under the existing `/api/admin` prefix, all
routes gated by `require_role(ADMIN)` (read-only — no `require_csrf_header` needed, matching
`GET /api/admin/providers`'s precedent).

### `GET /api/admin/overview?window=7|30|90`

`window` defaults to `30`, validated to exactly `{7, 30, 90}` (422 on anything else — a plain
`Literal[7, 30, 90]` query param, not a free-form int, so a typo'd value can't silently query
an unbounded or nonsensical range).

```json
{"data": {
  "window_days": 30,
  "total_users": 142,
  "active_users": 38,
  "new_users": 12,
  "resume_uploads": 9,
  "resumes_generated": 27,
  "jobs_searched": 210,
  "jobs_returned": 3105,
  "jobs_exported": 14,
  "llm_usage": 241,
  "api_usage": 224,
  "errors": 6,
  "providers": [
    {"id": "adzuna", "enabled": true, "connected": true, "request_count_24h": 42, "error_count_24h": 1},
    {"id": "anthropic", "enabled": true, "connected": true, "request_count_24h": 130, "error_count_24h": 0}
  ]
}, "error": null}
```

Definitions (each windowed to `now() - window_days` except where noted):
- `total_users` — unbounded `COUNT(users)`, not windowed (a running total, not a delta).
- `active_users` — `COUNT(users WHERE last_login_at >= since)`.
- `new_users` — `COUNT(users WHERE created_at >= since)`.
- `resume_uploads` — `COUNT(resumes WHERE uploaded_at >= since)`. A re-upload that replaces an
  existing resume bumps `updated_at`, not `uploaded_at` (confirmed against `resume.py`'s
  upload route before relying on this) — so this counts *first-time* uploads in the window,
  not "any upload activity." Documented here since it's a real, non-obvious distinction.
- `resumes_generated` — `COUNT(resume_versions WHERE created_at >= since)`.
- `jobs_searched` — `COUNT(usage_events WHERE event_type='job_search' AND created_at >= since)`
  (both successful and failed searches — a failed search still counts as a search attempt).
- `jobs_returned` — `SUM(usage_events.meta.result_count WHERE event_type='job_search' AND
  success=true AND created_at >= since)`. Computed in Python after fetching the window's rows
  (JSON-field aggregation isn't portably expressible in one SQL `SUM` across SQLite/Postgres),
  same approach `job_dedup.py` already uses for JSON-backed counts.
- `jobs_exported` — `COUNT(usage_events WHERE event_type='job_export' AND success=true AND
  created_at >= since)`.
- `llm_usage` — `COUNT(usage_events WHERE event_type='llm_request' AND created_at >= since)`.
- `api_usage` — `COUNT(usage_events WHERE created_at >= since)` (every event type combined —
  the one aggregate figure for "how much did admins/users hit external providers").
- `errors` — `COUNT(usage_events WHERE success=false AND created_at >= since)`.
- `providers` — reuses `admin_providers.py`'s existing `_provider_row` helper (already
  computes `enabled`/`connected`/24h counts), trimmed to the 4 fields Overview needs — not a
  reimplementation of that query.

### `GET /api/admin/analytics?window=7|30|90`

Same `window` validation. Returns 9 named datasets, each a list of `{label, value}` (breakdown
charts) or `{date, value}` (time-series charts) points, pre-bucketed server-side (one point per
day for `window=7`, one per day for `30`, one per week for `90` — a 90-day daily series is 90
points of mostly-noise on a chart this size; weekly buckets are more readable and the frontend
doesn't need bucket-width logic of its own):

```json
{"data": {
  "window_days": 30,
  "users_over_time": [{"date": "2026-08-13", "value": 3}, ...],
  "resume_generations": [{"date": "2026-08-13", "value": 1}, ...],
  "job_searches": [{"date": "2026-08-13", "value": 7}, ...],
  "jobs_discovered": [{"date": "2026-08-13", "value": 22}, ...],
  "most_searched_roles": [{"label": "data scientist", "value": 34}, ...],
  "most_searched_locations": [{"label": "london", "value": 51}, ...],
  "job_sources": [{"label": "adzuna", "value": 210}],
  "ai_usage": [{"date": "2026-08-13", "value": 9}, ...],
  "error_rates": [{"date": "2026-08-13", "value": 0.02}, ...]
}, "error": null}
```

- `users_over_time` — new-user count per bucket (`users.created_at`).
- `resume_generations` — `resume_versions.created_at` per bucket.
- `job_searches` — `usage_events` `event_type='job_search'` per bucket.
- `jobs_discovered` — `jobs.first_seen_at` per bucket (genuinely new listings, not re-seen
  ones — `last_seen_at` bumps on every re-upsert, `first_seen_at` doesn't).
- `most_searched_roles` — top 10 `usage_events.meta.query` values by frequency, `event_type=
  'job_search'`, lower-cased for grouping (`"Data Scientist"` and `"data scientist"` count as
  one label) — computed in Python (JSON field, same reason as `jobs_returned` above), not
  bucketed by date (a flat top-N over the whole window).
- `most_searched_locations` — same shape, off the new `meta.location` field.
- `job_sources` — `COUNT(...) GROUP BY provider` on `usage_events WHERE event_type=
  'job_search'` — one row today (`adzuna`), the query itself is provider-count-agnostic so a
  second provider needs no code change here, only a second row in `provider_settings`.
- `ai_usage` — `usage_events` `event_type='llm_request'` per bucket.
- `error_rates` — `(failed / total)` per bucket across all `usage_events`, not per-provider —
  a single system-wide error-rate line, matching §51's "error rates" as one dashboard concern
  rather than a per-provider breakdown (provider-specific error counts already live on the
  Providers tab from Spec 3).

Both `overview` and `analytics` share the day/week bucketing and JSON-field aggregation logic
— extracted into `app/core/admin_analytics.py` (a query-helper module, not a router) so the
two routes stay thin and the bucketing logic has one tested home rather than two copies.

### `GET /api/admin/audit-log?actor=&action=&from=&to=&page=`

- `actor` — optional `user_id` exact match.
- `action` — optional exact match against the known action strings (not an enum column in the
  DB — `action` is a free-text `String(100)` — so validated as "any non-empty string," not a
  closed set; the frontend's filter dropdown offers the known values as a convenience, but the
  backend doesn't reject an unlisted one, since new call sites can add new action strings over
  time without this route needing a matching update).
- `from`/`to` — optional ISO-date bounds on `created_at`.
- `page` — 1-indexed, fixed page size of 25 (matches `AdminUsersTable`'s existing convention —
  check the real constant there rather than assuming 25 if it differs).
- Response: `{"data": {"rows": [...], "total": N, "page": 1, "page_size": 25}, "error": null}`.
  Each row: `id`, `user_id`, the actor's `email` (one join, so the frontend doesn't need a
  separate user lookup per row — a `None` actor's row shows `user_id: null, email: null` for
  system-initiated or already-deleted-user entries), `action`, `target_type`, `target_id`,
  `meta`, `created_at`.
- Sorted `created_at DESC` (most recent first) — no other sort option for v1.

## Frontend

`AdminNav` (Spec 3) grows from 2 tabs to 5: `Users, Providers, Overview, Analytics, Audit
Logs` (existing two first, new three appended — no reordering of what's already shipped).

- **`/admin/overview`** — server component (`serverGet` pattern), a 7/30/90-day selector
  (client component wrapping the metric grid + provider-health strip, re-fetching on change —
  same shape as `JobFilters`/`JobDashboardResults`'s existing client-refetch pattern), a grid
  of metric cards (one per Overview field), and a condensed provider-health strip reusing the
  `connected`/`enabled` badge styling from `ProviderCard` (not the full card — just id +
  status dot + 24h error count per provider, one line each).
- **`/admin/analytics`** — same 7/30/90 selector, then one `recharts` component per dataset:
  `LineChart` for the 6 time-series (`users_over_time`, `resume_generations`, `job_searches`,
  `jobs_discovered`, `ai_usage`, `error_rates`), `BarChart` for the 3 breakdowns
  (`most_searched_roles`, `most_searched_locations`, `job_sources`). Each chart in
  its own `<Card>`, `ResponsiveContainer` for width, a shared color token from the existing
  Tailwind theme (not a new palette) — this is an internal admin tool, not a marketing surface,
  so default `recharts` styling with the project's existing border/background tokens is
  sufficient; no bespoke chart theme needed.
- **`/admin/audit-log`** — client-side filter bar (actor dropdown populated from
  `GET /api/admin/users` — already exists, reused rather than adding a new "list all admins"
  endpoint; action dropdown from the known static list above **plus** an "All" default; two
  date inputs) driving URL state, same `useSearchParams`-based pattern as
  `adminUserFilters.ts`/`jobFilters.ts` — a new `auditLogFilters.ts` pure-function module
  follows that exact precedent. Table columns: timestamp, actor email, action, target
  (`target_type`:`target_id`), and a expandable/truncated `meta` JSON cell. Pagination controls
  (prev/next + page number) matching whatever `AdminUsersTable` already uses, if it paginates —
  check during planning; if it doesn't (loads all users unpaginated, since user counts are
  small), this is the first paginated admin table in the app and sets the pattern.
- Proxy routes: `frontend/src/app/api/admin/overview/route.ts`,
  `.../admin/analytics/route.ts`, `.../admin/audit-log/route.ts` — all thin `serverGet`/
  `proxyToBackend` GET wrappers, no `{csrf: true}` (read-only), forwarding the query string
  through unchanged.
- New dependency: `recharts` (see brainstorming decision — chosen over Chart.js/hand-rolled SVG
  for idiomatic React composition and built-in tooltip/legend support).

## Testing

Backend: `app/core/admin_analytics.py`'s bucketing and JSON-aggregation helpers get direct
unit tests (day vs. week bucket boundaries, an empty-window case, a window with only failed
events). Route tests for all 3 endpoints: `test_admin_analytics_api.py` covering `/overview`
(each metric independently seeded and asserted, window boundary excluded correctly — an event
just outside the window doesn't count), `/analytics` (each of the 9 datasets, plus the
day-vs-week bucket-count for `window=7` vs `window=90`), `/audit-log` (each filter alone and
combined, pagination math, 403 for non-admin). The `search_jobs` location-meta addition gets
one assertion added to its existing test file, not a new one.

Frontend: no component-test infra exists in this repo (Spec 3's precedent) — `tsc --noEmit` +
`npm run build` + a manual-smoke-check step, matching Specs 2-3 exactly. The 3 new pure-function
modules this spec adds if any (`auditLogFilters.ts` at minimum) get real unit tests, same as
`adminUserFilters.ts`/`jobFilters.ts`.
