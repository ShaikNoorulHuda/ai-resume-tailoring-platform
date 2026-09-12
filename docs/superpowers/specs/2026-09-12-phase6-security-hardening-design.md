# Phase 6 Spec 1: Security, Rate Limiting & Validation Hardening — Design

Phase 6 ("Hardening") per [career_intel master prompt](../../../) §65/§36 covers: Security, Rate limiting, Validation, Error handling, Logging, Tests, Performance optimization. A full-codebase audit (2026-09-12, read-only, `career-intel-platform` backend + frontend) found error handling already solid (global exception handlers, no stack-trace leaks) and most gaps in the other areas are small, mechanical, no-migration-risk fixes. This spec scopes exactly those: **rate limiting gaps on sensitive routes, missing input-size validation, and two missing security headers.**

Deferred to later Phase 6 specs (human-confirmed ordering, 2026-09-12): performance (DB indexes + N+1 query batching), the datetime/timezone migration (`DateTime(timezone=True)` across all 12 models — invasive, needs its own migration + backfill-verification spec), and logging (needs an actual structured-logging design decision, not a patch) + broader test-coverage additions.

## Scope

### 1. Rate limiting gaps

Existing: `app/core/rate_limit.py`'s `limiter` (keyed on `X-Forwarded-For`/`X-Real-IP` via `get_ipaddr`, since the FastAPI backend sits behind the Next.js proxy) is already applied via `@limiter.limit("5/minute")` to `register`, `login`, `forgot-password`, and `@limiter.limit("10/minute")` to job search/match/export and JD create/analyze/tailor.

Missing, this spec adds:
- `POST /api/auth/reset-password` — `5/minute`. Currently the only defense against reset-token brute force is the token's own entropy (a `uuid4` hashed with Argon2); a per-IP limit adds defense-in-depth matching every other auth-token-consuming route's posture.
- `POST /api/auth/change-password` — `5/minute`. Currently an authenticated attacker (stolen session) can brute-force `current_password` with no throttle.
- `POST /api/resume/upload` — `10/minute`. Matches the existing `10/minute` tier already used for other CPU/parsing-heavy routes (job search, JD analyze); resume upload does PDF/DOCX text extraction per request with no throttle today.

Out of scope (accepted risk, documented, not fixed here): `POST /api/admin/providers/{id}/test` (admin-gated already, low risk); the pre-existing `Depends()`-eager-vs-lazy rate-limit-counting inconsistency noted in `.superpowers/sdd/progress.md` (a separate, larger refactor, not a gap this spec's routes introduce or worsen).

### 2. Validation — missing size limits

Existing: every route already has full Pydantic schema coverage (no raw-dict bodies) and the codebase never builds SQL by hand. The gap is specific fields with no `max_length`/bound at all, meaning attacker-controlled input of unbounded size can reach Argon2 hashing, LLM prompts, or DB storage before any check runs.

This spec adds `Field(max_length=...)` (or a `field_validator` where a schema doesn't already use `Field(...)`) to:
- `app/schemas/auth.py`: `RegisterRequest.password`/`ResetPasswordRequest.new_password`/`ChangePasswordRequest.new_password` → max 128 (already have `len(v) < 8` minimum via `field_validator`; add a matching upper bound in the same validator — an unbounded password is hashed by Argon2 per request, which is CPU-cost-proportional to input length). `RegisterRequest.full_name` → max 200 (matches `Resume`'s existing analogous `MAX_FILENAME_LENGTH = 200` precedent in `app/api/resume.py`).
- `app/schemas/job_description.py`: `JobDescriptionCreate.text` → max 50,000 (matches the existing manual `MAX_RAW_TEXT_LENGTH` cap in `app/api/job_descriptions.py:31`, moved earlier so oversized pasted text 422s at the schema layer instead of being fully received then checked — the URL-fetch path's fetched text still needs the existing manual post-fetch check, since the URL itself doesn't carry the fetched page's length). `JobDescriptionCreate.url` → max 2048 (a generous, conventional URL-length ceiling).
- `app/schemas/job.py`: `JobSearchParams.keywords`/`.location` → max 200 each (outbound-only fields forwarded to the Adzuna provider; bounds the request forwarded to a third party).

Out of scope (accepted, deferred): `app/schemas/resume.py`'s per-entry free-text fields (`ExperienceEntry.description`, etc.) — this is user-owned structured profile data already bounded indirectly by the 5MB file-upload cap and re-editable by the user; capping every nested field is a larger surface better scoped with product input on real-world resume lengths, not a mechanical hardening fix.

### 3. Security headers

`app/main.py`'s existing `security_headers` middleware sets `X-Frame-Options`, `X-Content-Type-Options`, `Strict-Transport-Security`, `Content-Security-Policy`. This spec adds two more, alongside the existing four (no restructuring):
- `Referrer-Policy: strict-origin-when-cross-origin` — prevents the full URL (which can carry a password-reset token as a query param, or a job-search query) from leaking to a third-party `Referer` header on an outbound link (e.g. "Open Original" job links, external avatar/CDN assets).
- `Permissions-Policy: geolocation=(), microphone=(), camera=()` — this app has no legitimate use for any of these; explicitly denying them is a standard low-cost hardening step.

Out of scope (deferred, needs env-specific config the audit didn't scope): `TrustedHostMiddleware` (would need a maintained allow-list of production hostnames, which isn't yet defined anywhere in `app/config.py`).

## Non-goals

This spec does not touch: error handling (already solid per audit), logging (separate spec, needs a design decision), performance/indexes (separate spec), the timezone/DateTime migration (separate spec), or `app/schemas/resume.py`'s nested free-text fields (deferred above).

## Testing

Each new rate limit gets a regression test proving the Nth request 429s (matching `tests/test_app_wiring.py`'s existing `login` 429 test pattern). Each new `max_length` gets a test proving a too-long value 422s and a boundary-valid value succeeds. The two new headers get an assertion appended to wherever the existing four are already tested (find that test file first — do not assume its name).
