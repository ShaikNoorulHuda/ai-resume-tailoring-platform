import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded

from app.api.auth import router as auth_router
from app.database import get_db


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import rate_limit_exceeded_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    return TestClient(app)


def test_forgot_password_unknown_email_does_not_leak(client):
    resp = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert resp.status_code == 200
    assert "dev_reset_token" not in resp.json()["data"]


def test_forgot_and_reset_password_flow(client):
    client.post("/api/auth/register", json={"email": "reset@example.com", "password": "oldpassword1", "full_name": "A"})

    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "reset@example.com"})
    assert forgot_resp.status_code == 200
    token = forgot_resp.json()["data"]["dev_reset_token"]
    assert token

    reset_resp = client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})
    assert reset_resp.status_code == 200
    assert reset_resp.json()["data"]["reset"] is True

    login_old = client.post("/api/auth/login", json={"email": "reset@example.com", "password": "oldpassword1"})
    assert login_old.status_code == 401

    login_new = client.post("/api/auth/login", json={"email": "reset@example.com", "password": "newpassword1"})
    assert login_new.status_code == 200


def test_reset_password_rejects_invalid_token(client):
    resp = client.post("/api/auth/reset-password", json={"token": "not-a-real-token", "new_password": "newpassword1"})
    assert resp.status_code == 400


def test_reset_password_token_is_single_use(client):
    client.post("/api/auth/register", json={"email": "reuse@example.com", "password": "oldpassword1", "full_name": "A"})
    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "reuse@example.com"})
    token = forgot_resp.json()["data"]["dev_reset_token"]

    first = client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})
    assert first.status_code == 200

    second = client.post("/api/auth/reset-password", json={"token": token, "new_password": "anotherpass1"})
    assert second.status_code == 400


def test_reset_password_too_long_rejected(client):
    client.post("/api/auth/register", json={"email": "resetlong@example.com", "password": "oldpassword1", "full_name": "A"})
    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "resetlong@example.com"})
    token = forgot_resp.json()["data"]["dev_reset_token"]

    resp = client.post("/api/auth/reset-password", json={"token": token, "new_password": "a" * 129})
    assert resp.status_code == 422


def test_reset_password_at_max_length_accepted(client):
    client.post("/api/auth/register", json={"email": "resetmax@example.com", "password": "oldpassword1", "full_name": "A"})
    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "resetmax@example.com"})
    token = forgot_resp.json()["data"]["dev_reset_token"]

    resp = client.post("/api/auth/reset-password", json={"token": token, "new_password": "a" * 128})
    assert resp.status_code == 200


def test_reset_password_token_too_long_rejected(client):
    resp = client.post("/api/auth/reset-password", json={"token": "a" * 257, "new_password": "newpassword1"})
    assert resp.status_code == 422


def test_reset_password_token_at_max_length_rejected_not_found(client):
    # 256 chars passes the schema bound; no matching token exists, so this
    # exercises the existing invalid-token path (400), not the new 422 bound.
    resp = client.post("/api/auth/reset-password", json={"token": "a" * 256, "new_password": "newpassword1"})
    assert resp.status_code == 400


def test_reset_password_rate_limited_after_five_attempts(client):
    payload = {"token": "not-a-real-token", "new_password": "newpassword1"}
    for _ in range(5):
        client.post("/api/auth/reset-password", json=payload)
    sixth = client.post("/api/auth/reset-password", json=payload)
    assert sixth.status_code == 429
    body = sixth.json()
    assert body["data"] is None
    assert "message" in body["error"]
