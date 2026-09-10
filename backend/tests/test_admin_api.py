import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin import router as admin_router
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.models.audit import AuditLog
from app.models.token import RefreshToken
from app.models.user import User, UserRole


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
