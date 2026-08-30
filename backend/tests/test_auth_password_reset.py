import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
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
