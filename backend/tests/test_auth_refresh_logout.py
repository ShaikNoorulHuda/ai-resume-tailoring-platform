import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def _register(client, email="refresh@example.com"):
    return client.post("/api/auth/register", json={"email": email, "password": "supersecret123", "full_name": "A"})


def test_refresh_rotates_token_and_old_one_stops_working(client):
    _register(client)
    old_refresh_cookie = client.cookies.get("refresh_token")

    resp = client.post("/api/auth/refresh", headers=CSRF)
    assert resp.status_code == 200
    new_refresh_cookie = client.cookies.get("refresh_token")
    assert new_refresh_cookie != old_refresh_cookie

    client.cookies.set("refresh_token", old_refresh_cookie)
    resp2 = client.post("/api/auth/refresh", headers=CSRF)
    assert resp2.status_code == 401


def test_refresh_without_csrf_header_rejected(client):
    _register(client)
    resp = client.post("/api/auth/refresh")
    assert resp.status_code == 403


def test_refresh_without_cookie_rejected(client):
    resp = client.post("/api/auth/refresh", headers=CSRF)
    assert resp.status_code == 401


def test_logout_clears_cookies_and_revokes_refresh_token(client):
    _register(client, "logout@example.com")
    resp = client.post("/api/auth/logout", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["logged_out"] is True

    resp2 = client.post("/api/auth/refresh", headers=CSRF)
    assert resp2.status_code == 401
