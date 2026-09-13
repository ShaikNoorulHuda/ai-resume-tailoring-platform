import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded

from app.api.auth import router as auth_router
from app.database import get_db

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import rate_limit_exceeded_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    return TestClient(app)


def _register(client, email="account@example.com", password="oldpassword1"):
    return client.post("/api/auth/register", json={"email": email, "password": password, "full_name": "A"})


def test_change_password_requires_csrf(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password", json={"current_password": "oldpassword1", "new_password": "newpassword1"}
    )
    assert resp.status_code == 403


def test_change_password_wrong_current_password_rejected(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "wrongpassword", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 401


def test_change_password_success_and_old_password_stops_working(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["changed"] is True

    old_login = client.post("/api/auth/login", json={"email": "account@example.com", "password": "oldpassword1"})
    assert old_login.status_code == 401

    new_login = client.post("/api/auth/login", json={"email": "account@example.com", "password": "newpassword1"})
    assert new_login.status_code == 200


def test_change_password_too_long_rejected(client):
    _register(client, email="changelong@example.com")
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "a" * 129},
        headers=CSRF,
    )
    assert resp.status_code == 422


def test_change_password_at_max_length_accepted(client):
    _register(client, email="changemax@example.com")
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "a" * 128},
        headers=CSRF,
    )
    assert resp.status_code == 200


def test_change_password_current_password_too_long_rejected(client):
    _register(client, email="changecurrentlong@example.com")
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "a" * 129, "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 422


def test_change_password_current_password_at_max_length_accepted(client):
    _register(client, email="changecurrentmax@example.com", password="a" * 128)
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "a" * 128, "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 200


def test_change_password_revokes_refresh_token_and_clears_cookies(client):
    _register(client, email="revoke-on-change@example.com")
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert "access_token" not in client.cookies
    assert "refresh_token" not in client.cookies

    refresh_resp = client.post("/api/auth/refresh", headers=CSRF)
    assert refresh_resp.status_code == 401


def test_deactivate_requires_auth(client):
    resp = client.post("/api/auth/deactivate", headers=CSRF)
    assert resp.status_code == 401


def test_deactivate_soft_deletes_and_blocks_future_login(client):
    _register(client, email="deactivate@example.com")
    resp = client.post("/api/auth/deactivate", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["deactivated"] is True

    login_resp = client.post("/api/auth/login", json={"email": "deactivate@example.com", "password": "oldpassword1"})
    assert login_resp.status_code == 403


def test_deactivate_revokes_refresh_token(client):
    _register(client, email="revoke@example.com")
    client.post("/api/auth/deactivate", headers=CSRF)
    refresh_resp = client.post("/api/auth/refresh", headers=CSRF)
    assert refresh_resp.status_code == 401


def test_change_password_rate_limited_after_five_attempts(client):
    _register(client, email="ratelimit-cp@example.com")
    payload = {"current_password": "wrongpassword", "new_password": "newpassword1"}
    for _ in range(5):
        client.post("/api/auth/change-password", json=payload, headers=CSRF)
    sixth = client.post("/api/auth/change-password", json=payload, headers=CSRF)
    assert sixth.status_code == 429
    body = sixth.json()
    assert body["data"] is None
    assert "message" in body["error"]
