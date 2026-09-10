# Phase 5 Spec 2: User Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the existing read-only `GET /api/admin/users` into full admin-triggered user management — role/active filters on the list, a `PATCH` for enable/disable/role-change, and a `DELETE` for hard delete — with lockout guards, session revocation, and audit logging, plus the `/admin` frontend UI to drive it.

**Architecture:** Two new routes (`PATCH`/`DELETE /api/admin/users/{id}`) added to the existing `app/api/admin.py`, backed by a new `AdminUserUpdate` Pydantic schema and two small local helpers (`_is_last_active_admin`, `_revoke_active_tokens`). No new tables. On the frontend, `/admin/page.tsx` moves from a static table to a server-fetched list handed to a new interactive `AdminUsersTable` client component (mirrors `/jobs`'s `JobDashboardResults` split), plus a new `AdminUserFilters` component and a reusable `Dialog` primitive for the delete confirmation.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Pydantic v2, pytest (backend); Next.js App Router, React, Tailwind, `radix-ui`'s `Dialog`, `vitest` (frontend) — all matching the existing codebase's conventions exactly.

## Global Constraints

- Design doc: `docs/superpowers/specs/2026-09-10-phase5-user-management-design.md` — read it before starting; this plan implements it exactly.
- Delete is a **hard delete**. Before `db.delete(user)`, bulk-delete that `user_id`'s rows from `refresh_tokens`, `password_reset_tokens`, `job_states`, `resume_versions`, `audit_log`, `usage_events` — none of these have an ORM cascade from `User`, and this repo's SQLite connection does not enforce `PRAGMA foreign_keys`, so skipping this leaves silent orphans instead of failing loudly.
- An admin can never change their own `role` (403). An admin can never disable, delete, or role-change-away-from-`ADMIN` the last active `ADMIN` account (409). An admin can never delete their own account via this route (403 — that's `/auth/deactivate`'s job).
- Disabling (`PATCH is_active=false`) or deleting a user revokes/removes their active `refresh_tokens` — mirrors `deactivate_account` in `app/api/auth.py`.
- Every successful `PATCH`/`DELETE` writes one `AuditLog` row: `action="admin_user_update"` (PATCH, `meta` holds only the field(s) that actually changed) or `action="admin_user_delete"` (DELETE, `meta={"email": ..., "role": ...}` captured before the row is gone). A `PATCH` whose payload matches the user's current values is a no-op — 200, unchanged user, no audit row.
- `PATCH`/`DELETE` both require `require_role(UserRole.ADMIN)` and `require_csrf_header`, matching every other state-changing route in this codebase (e.g. `app/api/job_states.py`).
- Backend commands run from `E:\career-intel-platform\backend`. Full suite: `python -m pytest -q`. Frontend commands run from `E:\career-intel-platform\frontend`. Full suite: `npm test`; typecheck: `npx tsc --noEmit`.

---

### Task 1: `GET /api/admin/users` role/active filters + shared row serializer

**Files:**
- Modify: `app/api/admin.py`
- Test: `tests/test_admin_api.py`

**Interfaces:**
- Produces: `_user_row(user: User) -> dict` — every later task in this file reuses it instead of re-inlining the serialization dict.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_admin_api.py`, inside the existing `client_and_users` fixture, one more user so filters have something to distinguish:

```python
@pytest.fixture()
def client_and_users(db_session):
    regular = User(id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U", role=UserRole.USER)
    admin = User(id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm", role=UserRole.ADMIN)
    inactive = User(
        id=str(uuid.uuid4()), email="inactive@example.com", password_hash=hash_password("x"), full_name="Inactive",
        role=UserRole.USER, is_active=False,
    )
    db_session.add_all([regular, admin, inactive])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_router, prefix="/api/admin")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin, inactive
```

Update the 4 existing test functions to match the fixture's new 4-tuple return. Replace them with:

```python
def test_regular_user_forbidden(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 403


def test_unauthenticated_rejected(client_and_users):
    client, regular, admin, inactive = client_and_users
    resp = client.get("/api/admin/users")
    assert resp.status_code in (401, 403)


def test_admin_can_list_users(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com", "admin@example.com", "inactive@example.com"}


def test_admin_can_search_users_by_email(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"q": "user@"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    # "user@" is not a substring of "admin@example.com" or
    # "inactive@example.com" -- only the regular user's email matches.
    assert emails == {"user@example.com"}
```

Then add:

```python
def test_admin_can_filter_users_by_role(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"role": "ADMIN"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"admin@example.com"}


def test_admin_can_filter_users_by_active_status(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"is_active": "false"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"inactive@example.com"}


def test_admin_can_combine_search_and_filters(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"q": "example.com", "role": "USER", "is_active": "true"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: the 3 new tests FAIL on their `emails ==` assertions — `role`/`is_active` aren't declared params on `list_users` yet, so FastAPI silently ignores them and the response still contains every user regardless of the filter.

- [ ] **Step 3: Add `_user_row` and the filters**

In `app/api/admin.py`, replace the whole file's current content with:

```python
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.database import get_db
from app.models.user import User, UserRole

router = APIRouter()


def _user_row(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


@router.get("/users", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_users(
    q: str | None = Query(default=None),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%"))
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    users = db.scalars(stmt.order_by(User.created_at.desc())).all()
    return {"data": [_user_row(u) for u in users], "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add app/api/admin.py tests/test_admin_api.py
git commit -m "feat(backend): add role/is_active filters to GET /api/admin/users"
```

---

### Task 2: `AdminUserUpdate` schema + `PATCH /api/admin/users/{id}`

**Files:**
- Create: `app/schemas/admin.py`
- Modify: `app/api/admin.py`
- Test: `tests/test_admin_api.py`

**Interfaces:**
- Consumes: `_user_row` from Task 1.
- Produces: `AdminUserUpdate` (pydantic schema, `is_active: bool | None`, `role: UserRole | None`), `_is_last_active_admin(db, user) -> bool`, `_revoke_active_tokens(db, user_id) -> None` — Task 3's `DELETE` route reuses `_is_last_active_admin`.

**Note on the "last active admin" guard's reachable cases:** because `require_role(ADMIN)` guarantees the *acting* user is themselves active+ADMIN, targeting a *different* user can never trip this guard — that other admin always remains, so the count is never zero. Self-role-change and self-delete are blocked unconditionally by their own separate checks regardless of admin count. The only case this guard actually blocks is a **sole active admin disabling their own account** via `is_active=false` (there's no self-block on `is_active`, unlike `role`) — that's what makes it worth having: without it, the last admin could accidentally lock everyone (including themselves) out of `/admin` with no code-level fix. The tests below reflect this: only one test exercises the real 409 path; the others confirm the *un*-blocked cases stay unblocked.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_admin_api.py`, two new imports alongside the existing ones:

```python
from app.models.audit import AuditLog
from app.models.token import RefreshToken
```

(Only add the two new imports — `AuditLog`, `RefreshToken` — the `create_access_token`/`hash_password` line already exists.)

```python
CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


def test_patch_requires_csrf(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": False})
    assert resp.status_code == 403


def test_patch_disables_a_user_and_revokes_tokens(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    db_session.add(RefreshToken(user_id=regular.id, token_hash="h", expires_at=regular.created_at))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["is_active"] is False

    db_session.refresh(regular)
    assert regular.is_active is False
    token = db_session.query(RefreshToken).filter_by(user_id=regular.id).one()
    assert token.revoked_at is not None

    audit = db_session.query(AuditLog).filter_by(action="admin_user_update", target_id=regular.id).one()
    assert audit.user_id == admin.id
    assert audit.meta == {"is_active": {"from": True, "to": False}}


def test_patch_enables_a_user(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{inactive.id}", json={"is_active": True}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    db_session.refresh(inactive)
    assert inactive.is_active is True


def test_patch_changes_role(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"role": "ADMIN"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["role"] == "ADMIN"
    db_session.refresh(regular)
    assert regular.role == UserRole.ADMIN


def test_patch_both_fields_in_one_call(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(
        f"/api/admin/users/{regular.id}", json={"role": "ADMIN", "is_active": False}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    audit = db_session.query(AuditLog).filter_by(action="admin_user_update", target_id=regular.id).one()
    assert audit.meta == {
        "role": {"from": "USER", "to": "ADMIN"},
        "is_active": {"from": True, "to": False},
    }


def test_patch_no_op_returns_200_without_audit_row(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": True}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert db_session.query(AuditLog).filter_by(action="admin_user_update").count() == 0


def test_patch_rejects_empty_body(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_patch_404s_for_unknown_user(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{uuid.uuid4()}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_patch_forbids_changing_own_role(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{admin.id}", json={"role": "USER"}, headers=CSRF_HEADERS)
    assert resp.status_code == 403


def test_patch_forbids_the_sole_admin_disabling_themselves(client_and_users):
    """The only reachable case for the last-active-admin 409: self-targeting
    via is_active (role has its own unconditional self-block instead, and
    targeting any *other* user always leaves the acting admin as the
    remaining active admin -- see this task's Interfaces note)."""
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{admin.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 409


def test_patch_allows_demoting_and_disabling_other_admins_when_acting_admin_remains(client_and_users, db_session):
    """Confirms the last-admin guard does NOT over-block: acting as `admin`,
    both demoting and then disabling a *different* admin succeed at every
    step, because `admin` itself is always still there as the one active
    admin left -- the 409 in the test above is specifically about
    self-targeting, not about admin headcount in general."""
    client, regular, admin, inactive = client_and_users
    second_admin = User(
        id=str(uuid.uuid4()), email="admin2@example.com", password_hash=hash_password("x"), full_name="Adm2",
        role=UserRole.ADMIN,
    )
    db_session.add(second_admin)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{second_admin.id}", json={"role": "USER"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    resp = client.patch(f"/api/admin/users/{second_admin.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: every new test FAILs with 405 Method Not Allowed (no `PATCH` route exists yet).

- [ ] **Step 3: Create the schema**

Create `app/schemas/admin.py`:

```python
from pydantic import BaseModel, model_validator

from app.models.user import UserRole


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    role: UserRole | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self):
        if self.is_active is None and self.role is None:
            raise ValueError("At least one of is_active or role must be provided")
        return self
```

- [ ] **Step 4: Add the helpers and the route**

In `app/api/admin.py`, update imports and add the helpers + route:

```python
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.token import RefreshToken
from app.models.user import User, UserRole
from app.schemas.admin import AdminUserUpdate

router = APIRouter()


def _user_row(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _revoke_active_tokens(db: Session, user_id: str) -> None:
    tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in tokens:
        token.revoked_at = now


def _is_last_active_admin(db: Session, user: User) -> bool:
    """True if `user` is currently an active ADMIN and no *other* active
    ADMIN exists -- i.e. an action that removes this user's admin status
    or active status would leave zero active admins."""
    if user.role != UserRole.ADMIN or not user.is_active:
        return False
    other_active_admins = db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.ADMIN, User.is_active.is_(True), User.id != user.id
        )
    )
    return other_active_admins == 0


@router.get("/users", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_users(
    q: str | None = Query(default=None),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%"))
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    users = db.scalars(stmt.order_by(User.created_at.desc())).all()
    return {"data": [_user_row(u) for u in users], "error": None}


@router.patch(
    "/users/{user_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def update_user(
    user_id: str,
    payload: AdminUserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if payload.role is not None and user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot change your own role")

    removes_admin_status = payload.role is not None and payload.role != UserRole.ADMIN
    removes_active_status = payload.is_active is False
    if (removes_admin_status or removes_active_status) and _is_last_active_admin(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    changes: dict[str, dict[str, object]] = {}
    if payload.role is not None and payload.role != user.role:
        changes["role"] = {"from": user.role.value, "to": payload.role.value}
        user.role = payload.role
    if payload.is_active is not None and payload.is_active != user.is_active:
        changes["is_active"] = {"from": user.is_active, "to": payload.is_active}
        user.is_active = payload.is_active
        if not payload.is_active:
            _revoke_active_tokens(db, user.id)

    if changes:
        db.add(
            AuditLog(
                user_id=current_user.id, action="admin_user_update", target_type="user", target_id=user.id,
                meta=changes,
            )
        )
    db.commit()
    db.refresh(user)
    return {"data": _user_row(user), "error": None}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: all PASS.

- [ ] **Step 6: Run the full backend suite**

Run: `python -m pytest -q`
Expected: no regressions (435 passed + this task's new tests, 2 skipped, going in).

- [ ] **Step 7: Commit**

```bash
git add app/schemas/admin.py app/api/admin.py tests/test_admin_api.py
git commit -m "feat(backend): PATCH /api/admin/users/{id} for enable/disable/role-change"
```

---

### Task 3: `DELETE /api/admin/users/{id}`

**Files:**
- Modify: `app/api/admin.py`
- Test: `tests/test_admin_api.py`

**Interfaces:**
- Consumes: `_is_last_active_admin` from Task 2 (delete's own session-revocation is a direct bulk `DELETE` on `refresh_tokens`, not `_revoke_active_tokens` — see Step 3).

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_admin_api.py` (add these model imports at the top alongside the existing ones):

```python
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
```

```python
def test_delete_requires_csrf(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{regular.id}")
    assert resp.status_code == 403


def test_delete_removes_user_and_all_dependent_rows(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users

    job = Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
        description="desc", requirements=[], skills=[], url="https://example.com/1",
    )
    db_session.add(job)
    jd = JobDescription(user_id=regular.id, title="JD", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()

    db_session.add(RefreshToken(user_id=regular.id, token_hash="h", expires_at=regular.created_at))
    db_session.add(PasswordResetToken(user_id=regular.id, token_hash="h2", expires_at=regular.created_at))
    db_session.add(AuditLog(user_id=regular.id, action="login", target_type="user", target_id=regular.id))
    db_session.add(UsageEvent(user_id=regular.id, event_type="job_search", success=True))
    db_session.add(JobState(user_id=regular.id, job_id=job.id, state="saved"))
    db_session.add(
        ResumeVersion(
            user_id=regular.id, job_description_id=jd.id, version_number=1,
            structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="/tmp/r.pdf",
        )
    )
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{regular.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True

    assert db_session.get(User, regular.id) is None
    assert db_session.query(RefreshToken).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(PasswordResetToken).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(UsageEvent).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(JobState).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(ResumeVersion).filter_by(user_id=regular.id).count() == 0
    # regular's own JobDescription cascades via the existing User.job_descriptions
    # relationship (cascade="all, delete-orphan"), not via this route's manual
    # bulk-deletes -- confirms that existing cascade still fires alongside them.
    assert db_session.get(JobDescription, jd.id) is None
    # The regular user's own login AuditLog row is gone too, but the new
    # admin_user_delete row (authored by the acting admin) must survive --
    # its target_id names the now-deleted user, which is fine since
    # AuditLog.target_id isn't a foreign key.
    delete_audit = db_session.query(AuditLog).filter_by(action="admin_user_delete", target_id=regular.id).one()
    assert delete_audit.user_id == admin.id
    assert delete_audit.meta == {"email": "user@example.com", "role": "USER"}


def test_delete_404s_for_unknown_user(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{uuid.uuid4()}", headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_delete_forbids_self_delete(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{admin.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 403


def test_delete_allows_removing_another_admin_when_acting_admin_remains(client_and_users, db_session):
    """The last-active-admin 409 guard on DELETE can never actually fire in
    practice: require_role(ADMIN) guarantees the acting user is themselves
    active+ADMIN, so deleting a *different* admin always leaves at least
    the acting admin behind, and deleting *yourself* is already blocked
    unconditionally by the separate self-delete check above -- there's no
    remaining path that reaches the guard. It stays in the route as cheap
    defense-in-depth (see the comment at its call site in delete_user), but
    the only thing worth asserting here is that it doesn't over-block this
    ordinary case.
    """
    client, regular, admin, inactive = client_and_users
    second_admin = User(
        id=str(uuid.uuid4()), email="admin2@example.com", password_hash=hash_password("x"), full_name="Adm2",
        role=UserRole.ADMIN,
    )
    db_session.add(second_admin)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{second_admin.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 200
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: the new tests FAIL with 405 (no `DELETE` route exists yet).

- [ ] **Step 3: Add the route**

In `app/api/admin.py`, add these imports:

```python
from sqlalchemy import delete, func, select
from app.models.job_state import JobState
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
```

(`RefreshToken` is already imported from Task 2 -- add `PasswordResetToken` alongside it on the same `from app.models.token import ...` line instead of a duplicate import line.)

Add the route after `update_user`:

```python
@router.delete(
    "/users/{user_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def delete_user(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete your own account")
    # Defense-in-depth, not currently reachable: require_role(ADMIN) means
    # current_user is always an active admin distinct from `user` at this
    # point (self-delete is already handled above), so `user` can never be
    # the *last* active admin -- current_user is always another one. Kept
    # so this route degrades safely if the self-delete check above is ever
    # changed independently.
    if _is_last_active_admin(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last active admin")

    deleted_meta = {"email": user.email, "role": user.role.value}

    # None of these six tables cascade from User via an ORM relationship
    # (only UserProfile/Resume/JobDescription do), and this repo's SQLite
    # connection doesn't enforce PRAGMA foreign_keys -- bulk-deleting them
    # explicitly is what actually revokes the user's sessions (deleting
    # refresh_tokens outright, not just marking revoked_at) and avoids
    # leaving orphaned rows behind.
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.execute(delete(JobState).where(JobState.user_id == user.id))
    db.execute(delete(ResumeVersion).where(ResumeVersion.user_id == user.id))
    db.execute(delete(AuditLog).where(AuditLog.user_id == user.id))
    db.execute(delete(UsageEvent).where(UsageEvent.user_id == user.id))
    db.delete(user)  # cascades UserProfile/Resume/JobDescription via their existing relationships

    db.add(
        AuditLog(
            user_id=current_user.id, action="admin_user_delete", target_type="user", target_id=user_id,
            meta=deleted_meta,
        )
    )
    db.commit()
    return {"data": {"deleted": True}, "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_admin_api.py -v`
Expected: all PASS.

- [ ] **Step 5: Run the full backend suite**

Run: `python -m pytest -q`
Expected: no regressions.

- [ ] **Step 6: Commit**

```bash
git add app/api/admin.py tests/test_admin_api.py
git commit -m "feat(backend): DELETE /api/admin/users/{id} hard-deletes a user and its dependent rows"
```

---

### Task 4: `Dialog` UI primitive

**Files:**
- Create: `src/components/ui/dialog.tsx`

**Interfaces:**
- Produces: `Dialog`, `DialogTrigger`, `DialogContent`, `DialogHeader`, `DialogTitle`, `DialogDescription`, `DialogFooter`, `DialogClose` -- Task 7's delete-confirm dialog imports these.

No test file -- this is a thin styling wrapper around a well-tested Radix primitive, same as `button.tsx`/`label.tsx` have no test file today.

- [ ] **Step 1: Create the component**

Create `src/components/ui/dialog.tsx`:

```tsx
"use client";

import * as React from "react";
import { Dialog as DialogPrimitive } from "radix-ui";

import { cn } from "@/lib/utils";

const Dialog = DialogPrimitive.Root;
const DialogTrigger = DialogPrimitive.Trigger;
const DialogClose = DialogPrimitive.Close;

function DialogOverlay({ className, ...props }: React.ComponentProps<typeof DialogPrimitive.Overlay>) {
  return (
    <DialogPrimitive.Overlay
      data-slot="dialog-overlay"
      className={cn(
        "fixed inset-0 z-50 bg-black/50 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0",
        className
      )}
      {...props}
    />
  );
}

function DialogContent({ className, children, ...props }: React.ComponentProps<typeof DialogPrimitive.Content>) {
  return (
    <DialogPrimitive.Portal>
      <DialogOverlay />
      <DialogPrimitive.Content
        data-slot="dialog-content"
        className={cn(
          "fixed top-1/2 left-1/2 z-50 w-full max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-xl bg-card p-6 text-card-foreground shadow-lg ring-1 ring-foreground/10 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95",
          className
        )}
        {...props}
      >
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="dialog-header" className={cn("flex flex-col gap-1.5 mb-4", className)} {...props} />;
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-footer"
      className={cn("mt-6 flex items-center justify-end gap-2", className)}
      {...props}
    />
  );
}

function DialogTitle({ className, ...props }: React.ComponentProps<typeof DialogPrimitive.Title>) {
  return (
    <DialogPrimitive.Title
      data-slot="dialog-title"
      className={cn("font-heading text-base font-medium", className)}
      {...props}
    />
  );
}

function DialogDescription({ className, ...props }: React.ComponentProps<typeof DialogPrimitive.Description>) {
  return (
    <DialogPrimitive.Description
      data-slot="dialog-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  );
}

export {
  Dialog,
  DialogTrigger,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
};
```

- [ ] **Step 2: Typecheck**

Run: `npx tsc --noEmit`
Expected: no new errors.

- [ ] **Step 3: Commit**

```bash
git add src/components/ui/dialog.tsx
git commit -m "feat(frontend): add Dialog UI primitive (Radix wrapper)"
```

---

### Task 5: `adminUserFilters.ts` (role/active filter URL state)

**Files:**
- Create: `src/lib/adminUserFilters.ts`
- Test: `src/lib/adminUserFilters.test.ts`

**Interfaces:**
- Produces: `AdminUserFilterState = { role: string; is_active: string }`, `DEFAULT_ADMIN_USER_FILTERS`, `parseAdminUserFilters(searchParams) -> AdminUserFilterState`, `adminUserFiltersToQueryString(filters) -> string` -- Task 7's `AdminUserFilters` component and `/admin/page.tsx` both use these.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/adminUserFilters.test.ts`:

```typescript
import { describe, expect, it } from "vitest";

import {
  DEFAULT_ADMIN_USER_FILTERS,
  adminUserFiltersToQueryString,
  parseAdminUserFilters,
} from "./adminUserFilters";

describe("parseAdminUserFilters", () => {
  it("returns defaults for every field when given an empty object", () => {
    expect(parseAdminUserFilters({})).toEqual(DEFAULT_ADMIN_USER_FILTERS);
  });

  it("reads role and is_active from single-value params", () => {
    const filters = parseAdminUserFilters({ role: "ADMIN", is_active: "false" });
    expect(filters).toEqual({ role: "ADMIN", is_active: "false" });
  });

  it("unwraps a repeated param to its first value", () => {
    const filters = parseAdminUserFilters({ role: ["ADMIN", "USER"] });
    expect(filters.role).toBe("ADMIN");
  });
});

describe("adminUserFiltersToQueryString", () => {
  it("omits both fields when left at their defaults", () => {
    expect(adminUserFiltersToQueryString(DEFAULT_ADMIN_USER_FILTERS)).toBe("");
  });

  it("includes role when set", () => {
    expect(adminUserFiltersToQueryString({ role: "ADMIN", is_active: "" })).toBe("role=ADMIN");
  });

  it("includes is_active when set", () => {
    expect(adminUserFiltersToQueryString({ role: "", is_active: "true" })).toBe("is_active=true");
  });

  it("includes both when set", () => {
    const qs = adminUserFiltersToQueryString({ role: "USER", is_active: "false" });
    expect(qs).toContain("role=USER");
    expect(qs).toContain("is_active=false");
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm test -- adminUserFilters`
Expected: FAIL -- `./adminUserFilters` module not found.

- [ ] **Step 3: Write the implementation**

Create `src/lib/adminUserFilters.ts`:

```typescript
export type AdminUserFilterState = {
  role: string;
  is_active: string;
};

export const DEFAULT_ADMIN_USER_FILTERS: AdminUserFilterState = {
  role: "",
  is_active: "",
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

export function parseAdminUserFilters(
  searchParams: Record<string, string | string[] | undefined>
): AdminUserFilterState {
  return {
    role: firstValue(searchParams.role),
    is_active: firstValue(searchParams.is_active),
  };
}

export function adminUserFiltersToQueryString(filters: AdminUserFilterState): string {
  const params = new URLSearchParams();
  if (filters.role) params.set("role", filters.role);
  if (filters.is_active) params.set("is_active", filters.is_active);
  return params.toString();
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `npm test -- adminUserFilters`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/adminUserFilters.ts src/lib/adminUserFilters.test.ts
git commit -m "feat(frontend): add adminUserFilters URL-state helpers"
```

---

### Task 6: Admin users proxy route (`PATCH`/`DELETE`)

**Files:**
- Create: `src/app/api/admin/users/[id]/route.ts`

**Interfaces:**
- Consumes: `proxyToBackend` from `src/lib/proxy.ts` (existing).

No test file -- every existing proxy route (`src/app/api/jobs/[id]/state/route.ts`) has none either; they're a thin, already-tested (`proxyToBackend`) pass-through.

- [ ] **Step 1: Create the route**

Create `src/app/api/admin/users/[id]/route.ts`:

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function PATCH(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/admin/users/${id}`, request, { csrf: true });
}

export async function DELETE(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/admin/users/${id}`, request, { csrf: true });
}
```

- [ ] **Step 2: Typecheck**

Run: `npx tsc --noEmit`
Expected: no new errors.

- [ ] **Step 3: Commit**

```bash
git add "src/app/api/admin/users/[id]/route.ts"
git commit -m "feat(frontend): proxy PATCH/DELETE for /api/admin/users/[id]"
```

---

### Task 7: `AdminUsersTable` (interactive rows: role select, enable/disable, delete)

**Files:**
- Create: `src/components/admin/AdminUsersTable.tsx`
- Modify: `src/lib/types.ts`

**Interfaces:**
- Consumes: `Dialog`/`DialogContent`/`DialogHeader`/`DialogTitle`/`DialogDescription`/`DialogFooter` (Task 4), `Button` (existing), `cn` (existing).
- Produces: `AdminUserRow` type (moved into `src/lib/types.ts` so both this component and `/admin/page.tsx` share one definition instead of `page.tsx`'s current locally-declared copy), `AdminUsersTable` component.

- [ ] **Step 1: Add the shared type**

In `src/lib/types.ts`, add:

```typescript
export type AdminUserRow = {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
};
```

- [ ] **Step 2: Create the component**

Create `src/components/admin/AdminUsersTable.tsx`:

```tsx
"use client";

import { ShieldCheck } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { AdminUserRow } from "@/lib/types";
import { cn } from "@/lib/utils";

function RoleBadge({ role }: { role: string }) {
  const isAdmin = role === "ADMIN";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
        isAdmin ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground"
      )}
    >
      {isAdmin && <ShieldCheck className="size-3" />}
      {role}
    </span>
  );
}

/**
 * Owns the row-level admin mutations for /admin: role change and
 * enable/disable both fire immediately (reversible, no confirmation);
 * delete opens a confirm Dialog first (irreversible). All three call the
 * PATCH/DELETE proxy at /api/admin/users/[id] and update local state on
 * success, matching SaveHideButtons' optimistic-with-rollback shape.
 */
export function AdminUsersTable({ initialUsers, currentUserId }: { initialUsers: AdminUserRow[]; currentUserId: string }) {
  const [users, setUsers] = useState(initialUsers);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminUserRow | null>(null);

  async function patchUser(id: string, body: { is_active?: boolean; role?: string }) {
    setPendingId(id);
    try {
      const res = await fetch(`/api/admin/users/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) return;
      const { data } = (await res.json()) as { data: AdminUserRow };
      setUsers((current) => current.map((u) => (u.id === id ? data : u)));
    } finally {
      setPendingId(null);
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    setPendingId(id);
    try {
      const res = await fetch(`/api/admin/users/${id}`, { method: "DELETE" });
      if (res.ok) {
        setUsers((current) => current.filter((u) => u.id !== id));
      }
    } finally {
      setPendingId(null);
      setDeleteTarget(null);
    }
  }

  return (
    <>
      <div className="overflow-x-auto rounded-xl border border-border/60 shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-muted/60 text-left">
            <tr>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Email</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Name</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Role</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Active</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Joined</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Last login</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Actions</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                  No users match these filters.
                </td>
              </tr>
            ) : (
              users.map((user, i) => {
                const isSelf = user.id === currentUserId;
                const pending = pendingId === user.id;
                return (
                  <tr
                    key={user.id}
                    className={cn(
                      "border-t border-border/60 transition-colors hover:bg-accent/60",
                      i % 2 === 1 && "bg-muted/20"
                    )}
                  >
                    <td className="px-4 py-2.5">{user.email}</td>
                    <td className="px-4 py-2.5">{user.full_name}</td>
                    <td className="px-4 py-2.5">
                      {isSelf ? (
                        <RoleBadge role={user.role} />
                      ) : (
                        <select
                          value={user.role}
                          disabled={pending}
                          onChange={(e) => patchUser(user.id, { role: e.target.value })}
                          className="rounded-lg border border-input bg-transparent px-2 py-1 text-xs"
                        >
                          <option value="USER">USER</option>
                          <option value="ADMIN">ADMIN</option>
                        </select>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <Button
                        variant={user.is_active ? "outline" : "default"}
                        size="sm"
                        disabled={pending}
                        onClick={() => patchUser(user.id, { is_active: !user.is_active })}
                      >
                        {user.is_active ? "Disable" : "Enable"}
                      </Button>
                    </td>
                    <td className="px-4 py-2.5 text-muted-foreground">
                      {new Date(user.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-2.5 text-muted-foreground">
                      {user.last_login_at ? new Date(user.last_login_at).toLocaleDateString() : "Never"}
                    </td>
                    <td className="px-4 py-2.5">
                      {!isSelf && (
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={pending}
                          onClick={() => setDeleteTarget(user)}
                        >
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <Dialog open={deleteTarget !== null} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {deleteTarget?.email}?</DialogTitle>
            <DialogDescription>
              This permanently deletes the account and all of its data. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={confirmDelete} disabled={pendingId === deleteTarget?.id}>
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
```

- [ ] **Step 3: Typecheck**

Run: `npx tsc --noEmit`
Expected: no new errors.

- [ ] **Step 4: Commit**

```bash
git add src/components/admin/AdminUsersTable.tsx src/lib/types.ts
git commit -m "feat(frontend): AdminUsersTable with role/enable-disable/delete actions"
```

---

### Task 8: `AdminUserFilters` + wire everything into `/admin`

**Files:**
- Create: `src/components/admin/AdminUserFilters.tsx`
- Modify: `src/app/admin/page.tsx`

**Interfaces:**
- Consumes: `parseAdminUserFilters`/`adminUserFiltersToQueryString`/`AdminUserFilterState` (Task 5), `AdminUsersTable` (Task 7), `AdminUserRow` (Task 7's addition to `src/lib/types.ts`).

- [ ] **Step 1: Create the filter bar**

Create `src/components/admin/AdminUserFilters.tsx`:

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { adminUserFiltersToQueryString, type AdminUserFilterState } from "@/lib/adminUserFilters";

export function AdminUserFilters({ initialFilters }: { initialFilters: AdminUserFilterState }) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: AdminUserFilterState) {
    setFilters(next);
    const qs = adminUserFiltersToQueryString(next);
    router.push(`/admin${qs ? `?${qs}` : ""}`);
  }

  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <select
        value={filters.role}
        onChange={(e) => apply({ ...filters, role: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All roles</option>
        <option value="USER">USER</option>
        <option value="ADMIN">ADMIN</option>
      </select>
      <select
        value={filters.is_active}
        onChange={(e) => apply({ ...filters, is_active: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All statuses</option>
        <option value="true">Active</option>
        <option value="false">Disabled</option>
      </select>
    </div>
  );
}
```

- [ ] **Step 2: Rewrite `/admin/page.tsx`**

Replace `src/app/admin/page.tsx` entirely with:

```tsx
import { AdminUserFilters } from "@/components/admin/AdminUserFilters";
import { AdminUsersTable } from "@/components/admin/AdminUsersTable";
import { adminUserFiltersToQueryString, parseAdminUserFilters } from "@/lib/adminUserFilters";
import { serverGet } from "@/lib/api";
import type { AdminUserRow, User } from "@/lib/types";

export default async function AdminUsersPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseAdminUserFilters(sp);
  const qs = adminUserFiltersToQueryString(filters);

  const [{ body: usersBody }, { body: meBody }] = await Promise.all([
    serverGet<AdminUserRow[]>(`/api/admin/users${qs ? `?${qs}` : ""}`),
    serverGet<User>("/api/auth/me"),
  ]);
  const users = usersBody.data ?? [];
  const currentUserId = meBody.data?.id ?? "";

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Users</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Enable, disable, change roles, or delete accounts. Usage analytics ship in a later phase.
      </p>
      <AdminUserFilters key={qs} initialFilters={filters} />
      <AdminUsersTable key={qs} initialUsers={users} currentUserId={currentUserId} />
    </main>
  );
}
```

(This drops `page.tsx`'s previous locally-declared `AdminUserRow` type and `RoleBadge` function -- both moved into `AdminUsersTable.tsx`/`src/lib/types.ts` in Task 7 -- and its previous inline `<table>` JSX, replaced by the two new components above.)

- [ ] **Step 3: Typecheck and build**

Run: `npx tsc --noEmit`
Expected: no errors.

Run: `npm run build`
Expected: succeeds (confirms the server/client component split and the new route are wired correctly).

- [ ] **Step 4: Run the full frontend test suite**

Run: `npm test`
Expected: all pass, including Task 5's new `adminUserFilters.test.ts`.

- [ ] **Step 5: Commit**

```bash
git add src/components/admin/AdminUserFilters.tsx src/app/admin/page.tsx
git commit -m "feat(frontend): wire AdminUserFilters + AdminUsersTable into /admin"
```

---

### Task 9: Full-suite verification

**Files:** none (verification only).

- [ ] **Step 1: Run the full backend suite**

Run (from `backend/`): `python -m pytest -q`
Expected: all pass, no regressions from the baseline before this plan started.

- [ ] **Step 2: Run the full frontend suite**

Run (from `frontend/`): `npm test && npx tsc --noEmit && npm run build`
Expected: all pass.

- [ ] **Step 3: Manual smoke check**

Since there's no browser-automation setup exercised elsewhere in this repo's plans, this step is a checklist for whoever executes the plan to eyeball once both servers are running: log in as an ADMIN user, visit `/admin`, confirm the role/active filters narrow the table, toggle another user's Enable/Disable, change their role, and delete a non-admin test user via the confirm dialog -- each should update the table without a page reload.

- [ ] **Step 4: Commit nothing (verification-only task)** — if either run fails, fix forward in a new commit before moving on.
