# Phase 5 Spec 2: User Management — Design

## Context

Phase 5 ("Admin") per [[career_intel_master_prompt]]'s §65 and the 6-phase build order, decomposed into 4 specs (confirmed during brainstorming, 2026-09-09):

1. Usage tracking foundation ✅ done — `docs/superpowers/specs/2026-09-09-phase5-usage-tracking-design.md`. `usage_events` table + instrumentation, no UI.
2. **User management** (this doc) — extends the existing read-only `GET /api/admin/users` (Phase 1) into admin-triggered enable/disable/delete/role-change, per master prompt §30.
3. Provider & AI configuration — DB-backed enable/disable for the one JobProvider/LLMProvider, AI settings.
4. Admin dashboard + audit log + analytics — reads from what 1-3 built.

Phase 1 already built: `User.role`/`is_active`/`last_login_at`, `require_role(ADMIN)` dependency, `GET /api/admin/users` (search by `?q=` email substring), and a read-only `/admin` frontend page whose own copy says "enable/disable, role changes, and usage analytics ship in a later phase." This spec ships that promise for enable/disable/role-change/delete; usage analytics stays Spec 4.

Master prompt §30 lists, verbatim: View users, Search users, Filter users, Disable account, Enable account, Delete account, View usage, View registration date, View last login. "View usage" is Spec 4 (reads `usage_events`, built by Spec 1). Everything else is this spec.

**Scope, locked in during brainstorming (2026-09-10):**
- **Delete is a hard delete**, not soft/anonymize. It reads as a distinct action from Disable in §30's list, and there's no requirement elsewhere in the master prompt to retain a deleted user's row. Because no model today declares an ORM `cascade` relationship from `User` to `RefreshToken`, `PasswordResetToken`, `JobState`, `ResumeVersion`, `AuditLog`, or `UsageEvent` (only `UserProfile`/`Resume`/`JobDescription` do), and this repo's SQLite connection does not enable `PRAGMA foreign_keys`, a bare `db.delete(user)` would silently leave orphaned rows in all six tables rather than fail loudly — the delete path must explicitly delete those six tables' rows for that `user_id` first, in the same transaction, before deleting the `User` row itself.
- **Lockout guards**, enforced in the route layer before any mutation:
  - An admin cannot change their own `role` (self-demotion is blocked entirely, not just when they're the last admin — simplest rule that can't be gamed).
  - An admin cannot disable, delete, or role-change-away-from-ADMIN the last active ADMIN account (`role == ADMIN and is_active == True`, counted excluding the target only where the action itself would reduce that count — i.e. the check is "would this action leave zero active admins?"). In practice, since `require_role(ADMIN)` guarantees the *acting* admin is themselves active, this guard only ever actually fires for a sole admin disabling their own account via `is_active` (the one self-targeting path with no separate unconditional block) — targeting any other user, or role-changing/deleting yourself, is already covered by the two unconditional rules above or by there always being at least one other active admin (the acting one) left. It's still worth enforcing generally rather than special-casing just that one path — cheap, and correct if the unconditional rules ever change independently.
- **Disabling or deleting a user revokes their active sessions** — same `RefreshToken.revoked_at = utcnow()` sweep the existing self-service `POST /auth/deactivate` route already does for itself, applied to the target user instead. Re-enabling does not restore revoked tokens (the user logs in again).
- **List filters**: `GET /api/admin/users` gains `?role=USER|ADMIN` and `?is_active=true|false`, combinable with the existing `?q=`. Covers §30's "Filter users" as distinct from "Search users."
- **Route shape**: `PATCH /api/admin/users/{id}` (body: `{"is_active": bool | None, "role": "USER" | "ADMIN" | None}`, both optional, at least one required) handles enable/disable and role-change — they're both partial updates to the same resource, and a caller can even do both in one call. `DELETE /api/admin/users/{id}` stays a separate, non-partial route since it's irreversible.
- **One `AuditLog` row per mutation** (existing table, existing pattern from `app/api/auth.py`'s register/login/password_change writes) — `action` is `"admin_user_update"` for `PATCH` (one fixed name regardless of whether the request changed `role`, `is_active`, or both — `meta` distinguishes which) and `"admin_user_delete"` for `DELETE`. `user_id` = the acting admin, `target_type="user"`, `target_id` = the affected user's id. `meta` for `admin_user_update` holds only the keys that actually changed, e.g. `{"role": {"from": "USER", "to": "ADMIN"}}`, `{"is_active": {"from": true, "to": false}}`, or both together; `meta` for `admin_user_delete` is `{"email": "...", "role": "..."}`, captured before the row is gone.
- **Frontend**: `/admin` becomes a client-interactive table. New `src/components/ui/dialog.tsx` (a thin Radix `Dialog` wrapper, matching the existing shadcn-style `button.tsx`/`card.tsx`) backs a confirm dialog for Delete specifically — Enable/Disable and role-change are reversible and apply immediately from inline controls, no confirmation needed. A filter bar (role dropdown + active toggle) reads/writes the URL search params, same pattern as `/jobs`'s `JobFilters`.

**Explicitly out of scope:**
- Any notion of a user editing their own account here — that's the existing `/auth/*` routes (self-deactivate, password change), untouched by this spec.
- Bulk actions (multi-select disable/delete) — §30 describes single-user actions only.
- "View usage" per user — Spec 4.
- Re-inviting or restoring a deleted user — deletion is final; creating a new account is the existing register flow.

## Data model

No new tables or columns. Reuses `User.role`/`User.is_active` (Phase 1) and `AuditLog` (Phase 1) exactly as they exist today.

## Backend routes (`app/api/admin.py`)

All three routes: `dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)]`, matching every other state-changing route in this codebase (e.g. `job_states.py`'s `PUT`/`DELETE`).

**`GET /api/admin/users`** (extended)
- New optional query params `role: UserRole | None` and `is_active: bool | None`, `AND`-combined with the existing `q` substring match on `email`.

**`PATCH /api/admin/users/{user_id}`**
- Body: `is_active: bool | None = None`, `role: UserRole | None = None`. 422 if both are `None` (nothing to do).
- 404 if `user_id` doesn't resolve to a `User`.
- If `role` is provided and `user_id == current_user.id` → 403 (`"Cannot change your own role"`).
- If the change would leave zero active admins (target is currently an active ADMIN, and either `role` is being set away from `ADMIN`, or `is_active` is being set to `False`, and no *other* active ADMIN exists) → 409 (`"Cannot remove the last active admin"`).
- Apply the field(s), and if `is_active` is being set `False`, revoke the target's active `RefreshToken`s (same loop as `deactivate_account`).
- Write one `AuditLog` row, `action="admin_user_update"`, reflecting whichever field(s) changed (both if both did) — one combined row per request, not one per field, `meta` including only the keys that actually changed (e.g. `{"is_active": {"from": ..., "to": ...}}`, or both keys if both changed). If neither field's value actually differs from the current row (e.g. `PATCH {"is_active": true}` on an already-active user), skip the mutation and the audit write entirely — still return 200 with the unchanged user (idempotent, not an error).
- `db.commit()`, return the updated user in the same shape `list_users` already returns per-row.

**`DELETE /api/admin/users/{user_id}`**
- 404 if `user_id` doesn't resolve.
- If `user_id == current_user.id` → 403 (deleting your own account is the existing `/auth/deactivate` flow's job, not this one's — this spec doesn't add "admin deletes self").
- If the target is the last active ADMIN → 409, same rule as above.
- Revoke the target's active `RefreshToken`s.
- Capture `{"email": user.email, "role": user.role.value}` for the audit row's `meta` before deleting anything.
- Delete, in order, all rows where `user_id == target.id` from: `refresh_tokens`, `password_reset_tokens`, `job_states`, `resume_versions`, `audit_log`, `usage_events` — then `db.delete(user)` (which cascades `UserProfile`/`Resume`/`JobDescription` via their existing ORM relationships). This also deletes the target's own prior audit history. Add the new `admin_user_delete` row *after* that cleanup step, in the same transaction: its `user_id` is the acting admin (who isn't being deleted) and its `target_id` is the now-gone user's id — safe because `AuditLog.target_id` is a plain string column, not a foreign key, so it doesn't need the row it names to still exist.
- `db.commit()`. Return `{"data": {"deleted": True}, "error": None}`.

## Error handling

- Every guard (self-role-change, last-admin, self-delete, not-found) raises before any mutation happens — no partial state on a rejected request.
- Delete's six-table manual cleanup happens inside the same request's transaction as the final `db.delete(user)` and `db.commit()` — if any step raises, nothing commits (SQLAlchemy session rolls back on the request's error path the same way every other route in this codebase relies on FastAPI's exception handling to do).

## Frontend

- `src/components/ui/dialog.tsx` — new Radix `Dialog.Root`/`Portal`/`Overlay`/`Content` wrapper, styling matched to `card.tsx`'s existing tokens.
- `/admin` (`src/app/admin/page.tsx`) changes from a plain server component to a server component that fetches the initial list and hands it to a new client component (`AdminUsersTable`, mirroring `/jobs`'s `JobDashboardResults` split) which owns the interactive bits:
  - Inline role `<select>` per row (disabled for the current admin's own row).
  - Inline enable/disable toggle button per row.
  - Delete button per row → opens the new `Dialog` confirming "Delete `<email>`? This cannot be undone." → on confirm, calls the proxy route, removes the row from local state on success.
  - Each action calls a new Next.js API proxy route (`/api/admin/users/[id]/route.ts`, `PATCH`/`DELETE`, mirroring the existing proxy pattern in `src/app/api/jobs/...`) forwarding to the backend with the CSRF header.
- New `AdminUserFilters` client component (role `<select>`, active `<select>`), same URL-param-driven pattern as `jobFilters.ts`/`JobFilters`, keyed on the query string like `/jobs`'s `key={qs}` fix so filter changes actually remount the table.

## Testing

- `test_admin_api.py` (extends the existing file):
  - `?role=`/`?is_active=` filters, combined with `?q=`, each independently and together.
  - `PATCH`: enable, disable (asserts target's active refresh tokens are revoked), role USER→ADMIN, role ADMIN→USER, both fields in one call, 422 on empty body, 404 on unknown id, 403 on self-role-change, 409 on last-admin demotion/disable, each successful case asserts exactly one new matching `AuditLog` row with correct `meta`.
  - `DELETE`: success removes the `User` row and all six dependent tables' rows for that id (assert via direct query, not just the 200 response), 403 on self-delete, 404 on unknown id, 409 on last-admin delete, asserts the acting admin's own `AuditLog`/`UsageEvent` rows are untouched.
  - CSRF: existing pattern — a request missing the CSRF header on `PATCH`/`DELETE` gets 403 (mirrors how `job_states.py`'s tests cover its own `PUT`/`DELETE`).
- Frontend: this repo has no component-rendering test setup today (no `@testing-library/react`; every existing `.test.ts` — `jobFilters.test.ts`, `validation/*.test.ts` — tests a pure module, not a rendered component). Matching that exact scope: a new `adminUserFilters.ts` (parse/query-string helpers for the role/active filter bar, same shape as `jobFilters.ts`) gets a `vitest` unit test file mirroring `jobFilters.test.ts`. `AdminUsersTable`/`AdminUserFilters`/`dialog.tsx` themselves get no automated test in this spec — introducing component-test infrastructure is a separate concern, out of scope here.
