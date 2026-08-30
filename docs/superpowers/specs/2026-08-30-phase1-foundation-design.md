# AI Career Intelligence Platform — Phase 1: Foundation

Design spec. Status: approved by user 2026-08-30.

## 1. Scope

This is the first of several specs implementing the full "AI Career
Intelligence Platform" master prompt. The master prompt describes ~8
largely-independent subsystems (auth/foundation, resume engine, JD analysis,
resume-JD matching, resume tailoring/PDF, job discovery engine, Excel export,
admin portal). Building all of it under one spec/plan would be unreviewable,
so it is decomposed by the master prompt's own phase breakdown (its section
65). This spec covers **Phase 1 — Foundation** only:

- Project scaffold (backend + frontend, design system)
- Authentication (register, login, JWT access+refresh, logout, password
  reset stub)
- Database + migrations
- User roles (USER, ADMIN)
- Dashboard shell (with disabled/"coming soon" affordances for features not
  yet built)
- Career Profile CRUD

Out of scope for this spec (each gets its own spec later, same process):
resume upload/parsing, JD analysis, matching engine, AI resume tailoring,
PDF generation, job provider integrations, job search/filters/dedup, Excel
export, full admin portal, notifications, scheduled job alerts.

## 2. Architecture

Two separate applications, communicating server-side only (browser never
calls the backend directly):

```
E:\career-intel-platform\
  backend/                  FastAPI (Python)
    app/
      main.py
      config.py             env-driven settings (pydantic-settings)
      database.py           SQLAlchemy engine/session (SQLite dev,
                             Postgres prod via DATABASE_URL)
      models/               users, user_profiles, refresh_tokens,
                             password_reset_tokens, audit_log
      schemas/               Pydantic request/response
      api/
        auth.py              register/login/refresh/logout/me/
                              forgot-password/reset-password
        profile.py           career profile CRUD
        admin.py             stub: list users (minimal, expands later)
      core/
        security.py          password hashing (argon2), JWT issue/verify
        deps.py               get_current_user, require_role
      migrations/            Alembic
    tests/
    requirements.txt
    .env.example

  frontend/                 Next.js + TypeScript + Tailwind + shadcn/ui
    src/
      app/
        (public)/            landing, login, register
        (app)/                dashboard, profile, settings — layout
                              enforces auth via server-side check
        (admin)/              admin shell — layout enforces ADMIN role,
                              stub page only this phase
      components/            design system primitives via shadcn
      lib/                   API client (forwards cookies to backend
                              from server components/route handlers),
                              shared types
    .env.example

  docs/superpowers/specs/
```

Rationale for split backend: matches spec section 3's stated preference
(Python for parsing/NLP/PDF work needed in later phases) and mirrors the
proven FastAPI + Next.js pattern already running on this machine
(`E:\talentos-ai`), reducing architectural risk for later phases.

## 3. Database schema (Phase 1 tables)

```
users
  id UUID pk, email unique, password_hash, full_name,
  role enum(USER, ADMIN), is_active bool default true,
  created_at, updated_at, last_login_at

user_profiles                 (1:1 users — "Career Profile", master
                               prompt section 28)
  id UUID pk, user_id fk unique,
  phone, location,
  current_role, target_roles JSON, years_experience,
  industries JSON,
  skills JSON,                 {programming:[], data:[], cloud:[],
                                 ai_ml:[], databases:[], tools:[]}
  preferred_countries JSON, preferred_cities JSON,
  remote_preference enum(remote, hybrid, onsite, any),
  salary_min, salary_max, salary_currency,
  job_types JSON,
  work_authorization nullable,
  updated_at

refresh_tokens
  id UUID pk, user_id fk, token_hash, expires_at,
  revoked_at nullable, created_at

password_reset_tokens
  id UUID pk, user_id fk, token_hash, expires_at,
  used_at nullable, created_at

audit_log                     (stub now; admin portal in a later phase
                               reads/extends this — master prompt section 36)
  id UUID pk, user_id fk nullable, action, target_type, target_id,
  meta JSON, created_at
```

Indexes: `users.email` unique; `refresh_tokens.token_hash` and
`password_reset_tokens.token_hash` indexed for fast lookup/revocation.
`profile_completeness %` is computed on read from filled fields, not stored,
to avoid a derived-value staleness bug.

Dev DB is SQLite; prod is Postgres, both via `DATABASE_URL` and the same
SQLAlchemy models. Column types are kept Postgres-portable (JSON not JSONB,
no native ARRAY, UUID stored as string) so the dialect switch at prod
deploy time doesn't require model changes.

## 4. Auth flow

- **Register**: email + password + full_name → argon2 hash → create user
  (role=USER) → issue access token (15 min) + refresh token (7 days) as
  separate JWTs → set both as httpOnly, secure, samesite=lax cookies.
- **Login**: verify hash, same issuance. Rate-limited (5/min/IP via
  slowapi) against credential stuffing.
- **Refresh**: `/auth/refresh` rotates the refresh token — old one is
  revoked, a new one issued — standard rotation to limit replay window.
- **Logout**: revoke the refresh token server-side, clear both cookies.
- **`/auth/me`**: returns current user + profile completeness %.
- **Password reset**: `/auth/forgot-password` generates a token, stores
  only its hash, and in this phase returns the raw token directly in the
  response (dev-mode stand-in for emailing it — no email provider is wired
  yet, per user decision); `/auth/reset-password` validates the token
  against the stored hash and updates the password. Wiring a real email
  provider (Resend/SMTP) behind `EMAIL_PROVIDER` env var is left for a
  later phase — the token/endpoint contract doesn't change when that
  lands.
- **RBAC**: `require_role(ADMIN)` FastAPI dependency guards admin routes
  server-side — the actual authorization boundary. The Next.js `(admin)`
  layout also checks role, but only for UX (redirect before rendering);
  it is never relied on for security.

## 5. API endpoints (Phase 1)

```
POST /api/auth/register
POST /api/auth/login
POST /api/auth/refresh
POST /api/auth/logout
POST /api/auth/forgot-password
POST /api/auth/reset-password
GET  /api/auth/me

POST /api/auth/change-password   (authenticated; verifies current password)
POST /api/auth/deactivate        (authenticated; soft-delete — is_active=false)

GET  /api/profile
PUT  /api/profile

GET  /api/admin/users        (ADMIN only; list + search — minimal now,
                              full admin user management is a later phase)
```

Consistent response envelope: `{data, error}`. Validation failures return
422 with per-field detail. No stack traces or internal error detail are
ever returned to the client (master prompt section 40).

## 6. Frontend pages

- **Landing**: hero, feature sections, "how it works", dashboard preview,
  pricing shell (UI only, no billing logic), footer — per master prompt
  section 5.
- **Register / Login**: forms per section 6.
- **Dashboard**: welcome message using the user's name, profile
  completeness card, and empty-state CTAs for features not yet built
  ("Upload resume", "Find matching jobs") — shown disabled with a "coming
  soon" tooltip rather than hidden, so navigation stays honest about what
  exists (master prompt section 64: no dead buttons pretending to work,
  but a clearly-labeled future feature is acceptable).
- **Career Profile**: edit form matching the `user_profiles` schema.
- **Settings**: profile, password change, delete account (soft-delete:
  `is_active=false`, data retained per section 37 until a hard-delete
  flow is built).

Sidebar nav follows master prompt section 62; items beyond Phase 1 (My
Resume, Find Jobs, Saved Jobs, etc.) are visible but disabled with a
tooltip explaining they ship in a later phase.

## 7. Security (Phase 1)

- Argon2 password hashing.
- JWT signed HS256, secret from env, validated non-empty and ≥32 chars at
  startup (fail fast rather than run insecurely).
- httpOnly + secure + samesite=lax cookies for both tokens.
- CSRF mitigation: samesite=lax plus a custom header requirement on
  mutating requests (defense in depth since the API is same-site via the
  Next.js proxy).
- Input validation via Pydantic schemas on every endpoint.
- Rate limiting on auth routes.
- SQL injection: not applicable — ORM uses parameterized queries
  throughout.
- CORS locked to the frontend origin only.
- Security headers (HSTS, X-Frame-Options, CSP) via middleware.
- No secrets ever reach the frontend bundle (backend-only env vars).
- `audit_log` write on register, login, and role change.
- Ownership check on every profile read/write: a user can only read/write
  their own `user_profiles` row, enforced server-side by filtering on
  `current_user.id`, never trusting a client-supplied user id.

## 8. Testing (Phase 1)

- **Backend (pytest)**: register/login/refresh/logout happy paths;
  profile CRUD ownership (user A cannot read/write user B's profile);
  password reset end-to-end; RBAC guard rejects non-admin on
  `/api/admin/users`; rate limit triggers on repeated failed logins.
- **Frontend**: form validation logic unit-tested (Vitest); key flows
  (register → login → view dashboard → edit profile) smoke-tested
  manually for this phase.
- Full E2E automation (master prompt section 56) is deferred to the
  hardening phase (section 65, Phase 6), once there's a full user journey
  to actually exercise.

## Deferred to later specs (unchanged from master prompt, for tracking)

Resume upload/parsing/versioning, JD upload/extraction, resume-JD
matching engine, AI resume tailoring + ATS scoring, PDF template engine,
job provider abstraction + integrations, job search/filters/dedup/match
scoring, saved jobs, search history, Excel export, full admin portal
(analytics, provider management, LLM config, audit log UI), notifications,
scheduled job alerts, feature flags, file storage abstraction (S3), and
the "future-ready" modules in section 52.
