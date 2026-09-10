import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin import router as admin_router
from app.core.security import create_access_token, hash_password
from app.database import get_db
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
