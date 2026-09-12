# Phase 6 Spec 1: Security, Rate Limiting & Validation Hardening — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the rate-limiting and input-validation gaps found by the 2026-09-12 hardening audit (see design doc `docs/superpowers/specs/2026-09-12-phase6-security-hardening-design.md`), plus add two missing security response headers. All backend-only, no schema migration, no frontend changes.

**Tech Stack:** FastAPI/SQLAlchemy backend at `E:\career-intel-platform\backend` (existing — `slowapi` for rate limiting, Pydantic v2 for schemas). No frontend work in this spec.

## Global Constraints

- New rate limits use the exact existing pattern: `@router.post(...)` then `@limiter.limit("N/minute")` then a function whose first parameter is `request: Request` (slowapi requires this parameter name and position to find the request object) — copy `register`'s/`login`'s exact decorator order and parameter placement in `app/api/auth.py`, do not invent a different wiring.
- `limiter` is imported as `from app.core.rate_limit import limiter`, already imported in `app/api/auth.py`; `app/api/resume.py` needs a new import for it.
- Rate-limit tests use the exact pattern of `tests/test_app_wiring.py::test_login_rate_limited_after_five_attempts`: hit the route N times, assert the (N+1)th is `429`, assert the body's `{"data": None, "error": {"message": ...}}` envelope shape.
- New `max_length` values go on the existing `Field(...)`/`field_validator` machinery already present in each schema — do not restructure a schema's existing validators, only add the length bound.
- Every new/changed schema constraint gets a test in that route's existing test file (find it first — do not assume names) proving both a too-long value 422s and a boundary-valid value still succeeds (so a bound isn't accidentally set too low for real input).
- Security-header tests append to `tests/test_app_wiring.py::test_security_headers_present`, not a new test function — it already asserts on the same response object shape this task needs.

---

### Task 1: Rate limits on reset-password, change-password, resume upload

**Files:**
- Modify: `backend/app/api/auth.py` (2 routes: `reset_password`, `change_password`)
- Modify: `backend/app/api/resume.py` (1 route: `upload_resume`; needs a new `Request`/`limiter` import)
- Test: `backend/tests/test_auth_*.py` (find the real files covering reset-password and change-password — likely `test_auth_password_reset.py`/`test_auth_change_password.py` or similar; read them first) and `backend/tests/test_resume_*.py` (find the real upload test file)

**Interfaces:** No new interfaces — reuses the existing `limiter` from `app/core/rate_limit.py`.

- [ ] **Step 1: Read the real current files**

Read `app/api/auth.py`'s `reset_password` and `change_password` functions (their current exact signatures), `app/api/resume.py`'s `upload_resume` function and its current imports, and the real test files covering these three routes (grep for `reset-password`, `change-password`, `/upload` across `tests/`) before writing anything — match each file's exact current fixture/import style.

- [ ] **Step 2: Write the failing tests**

For each of the 3 routes, add a test in its existing test file following `test_login_rate_limited_after_five_attempts`'s exact shape: call the route 5 times (any valid-shaped-but-failing or repeatable payload — e.g. an invalid/expired token for reset-password, a wrong `current_password` for change-password, a valid small file for resume upload since a successful upload doesn't prevent the *next* call from still being rate-limited), assert the 6th call is `429` with the `{"data": None, "error": {"message": ...}}` envelope.

For `change-password` and `resume/upload`, which require an authenticated session (`Depends(get_current_user)`/cookie), reuse whatever authenticated-client fixture that test file already uses elsewhere (do not invent a new one).

Run the new tests, confirm they currently pass through to a non-429 response on every attempt (RED for the 429 assertion — the limiter isn't applied yet, so the 6th call won't be 429).

- [ ] **Step 3: Implement**

In `app/api/auth.py`, change:
```python
@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
```
to:
```python
@router.post("/reset-password")
@limiter.limit("5/minute")
def reset_password(request: Request, payload: ResetPasswordRequest, db: Session = Depends(get_db)):
```

And:
```python
@router.post("/change-password", dependencies=[Depends(require_csrf_header)])
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
```
to:
```python
@router.post("/change-password", dependencies=[Depends(require_csrf_header)])
@limiter.limit("5/minute")
def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
```
(`Request` and `limiter` are already imported in `app/api/auth.py` — verify before assuming, since `reset_password`/`change_password` didn't previously need `Request`.)

In `app/api/resume.py`, add imports:
```python
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status

from app.core.rate_limit import limiter
```
(merge `Request` into the existing `fastapi` import line rather than adding a second one; add the `limiter` import near the other `app.core` imports.)

Change:
```python
@router.post("/upload", dependencies=[Depends(require_csrf_header)])
async def upload_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
```
to:
```python
@router.post("/upload", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
```

- [ ] **Step 4: Run tests, expect GREEN**

Run the 3 affected test files. Expect all pass, including the 3 new 429 tests.

- [ ] **Step 5: Commit**

```bash
git add app/api/auth.py app/api/resume.py tests/<the 3 real test files>
git commit -m "feat(backend): rate-limit reset-password, change-password, resume upload"
```

---

### Task 2: Validation — max_length on unbounded input fields

**Files:**
- Modify: `backend/app/schemas/auth.py`
- Modify: `backend/app/schemas/job_description.py`
- Modify: `backend/app/schemas/job.py`
- Test: `backend/tests/test_auth_*.py`, `backend/tests/test_job_descriptions_*.py`, `backend/tests/test_jobs_search_route.py` (find the real files — read each schema's existing test coverage first)

**Interfaces:** No new interfaces — adds bounds to existing fields.

- [ ] **Step 1: Read the real current schema files and their existing tests**

Read `app/schemas/auth.py`, `app/schemas/job_description.py`, `app/schemas/job.py` in full (already read once during design; re-verify nothing changed), and grep each field name across `tests/` to find where each schema is already exercised.

- [ ] **Step 2: Write the failing tests**

For each bound below, add (to the relevant existing test file) a test that a value 1 character over the limit 422s, and a test that a value at exactly the limit succeeds (or, for routes already covered by a happy-path test, confirm that existing test's value is under the new limit rather than duplicating it — don't add a redundant boundary-valid test if one already effectively covers it).

Bounds to add:
- `app/schemas/auth.py`:
  - `RegisterRequest.full_name`: add a `field_validator` check (or convert to `Field(max_length=200)` if that doesn't conflict with the existing `full_name_not_blank` validator — Pydantic v2 allows both `Field(max_length=...)` and a `field_validator` on the same field) — max 200.
  - `RegisterRequest.password`, `ResetPasswordRequest.new_password`, `ChangePasswordRequest.new_password`: extend each field's existing `password_strength` `field_validator` (there are 3 near-identical copies, one per schema — extend all 3 the same way, don't consolidate them into a shared function as part of this task, that's a separate refactor) to also raise if `len(v) > 128`, alongside the existing `len(v) < 8` check.
- `app/schemas/job_description.py`:
  - `JobDescriptionCreate.text`: `Field(default=None, max_length=50_000)` — matches `app/api/job_descriptions.py`'s existing `MAX_RAW_TEXT_LENGTH` (read that file to confirm the exact current constant name/value before hardcoding 50_000 here — if it has since changed, use the real value and reference it in a comment, don't silently diverge).
  - `JobDescriptionCreate.url`: `Field(default=None, max_length=2048)`.
  - Both fields currently declare `text: str | None = None` (no `Field(...)` today) — importing `Field` from `pydantic` if not already imported in this file.
- `app/schemas/job.py`:
  - `JobSearchParams.keywords`: `Field(default=None, max_length=200)`.
  - `JobSearchParams.location`: `Field(default=None, max_length=200)`.
  - Import `Field` from `pydantic` if not already imported in this file.

- [ ] **Step 3: Run tests to verify they fail (RED)**

Run the affected test files — the new too-long-value tests should currently succeed (200, not 422) since no bound exists yet.

- [ ] **Step 4: Implement the bounds above**

- [ ] **Step 5: Run tests, expect GREEN**

Run all affected test files plus a targeted run of anything already testing register/reset-password/change-password/JD-create/job-search to confirm no legitimate existing test payload now exceeds a new bound (if one does, the bound is wrong — raise it, don't shrink the test's real-world-representative value).

- [ ] **Step 6: Commit**

```bash
git add app/schemas/auth.py app/schemas/job_description.py app/schemas/job.py tests/<the real test files>
git commit -m "feat(backend): add max_length validation on unbounded auth/JD/job-search fields"
```

---

### Task 3: Security headers — Referrer-Policy, Permissions-Policy

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_app_wiring.py`

**Interfaces:** No new interfaces — extends the existing `security_headers` middleware.

- [ ] **Step 1: Write the failing test**

Extend `tests/test_app_wiring.py::test_security_headers_present` (do not add a new test function — this one already hits `/api/auth/me` and asserts on the same response) with:
```python
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("permissions-policy") == "geolocation=(), microphone=(), camera=()"
```

- [ ] **Step 2: Run test to verify it fails (RED)**

Run `python -m pytest tests/test_app_wiring.py::test_security_headers_present -v` — expect FAIL, the two new headers aren't set yet.

- [ ] **Step 3: Implement**

In `app/main.py`, extend the existing middleware:
```python
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response
```

- [ ] **Step 4: Run test, expect GREEN**

Run `python -m pytest tests/test_app_wiring.py -v` — expect all pass.

- [ ] **Step 5: Commit**

```bash
git add app/main.py tests/test_app_wiring.py
git commit -m "feat(backend): add Referrer-Policy and Permissions-Policy security headers"
```

---

### Task 4: Full backend-suite verification

**Files:** none (verification only).

- [ ] Run `python -m pytest -q` from `backend/` — expect all pass, no regressions (baseline before this spec: 540 passed/2 skipped, per `.superpowers/sdd/progress.md`; should be higher after Tasks 1-3's new tests).
- [ ] Commit nothing (verification-only) — if anything fails, fix forward in a new commit.
