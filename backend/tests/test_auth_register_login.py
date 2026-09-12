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


def test_register_creates_user_and_sets_cookies(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "new@example.com", "password": "supersecret123", "full_name": "New User"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["data"]["email"] == "new@example.com"
    assert body["data"]["role"] == "USER"
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies


def test_register_duplicate_email_rejected(client):
    client.post("/api/auth/register", json={"email": "dup@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/register", json={"email": "dup@example.com", "password": "supersecret123", "full_name": "B"})
    assert resp.status_code == 409


def test_register_weak_password_rejected(client):
    resp = client.post("/api/auth/register", json={"email": "weak@example.com", "password": "short", "full_name": "A"})
    assert resp.status_code == 422


def test_login_with_correct_credentials(client):
    client.post("/api/auth/register", json={"email": "login@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/login", json={"email": "login@example.com", "password": "supersecret123"})
    assert resp.status_code == 200
    assert "access_token" in resp.cookies


def test_login_with_wrong_password_rejected(client):
    client.post("/api/auth/register", json={"email": "login2@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/login", json={"email": "login2@example.com", "password": "wrongpassword"})
    assert resp.status_code == 401


def test_register_full_name_too_long_rejected(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "longname@example.com", "password": "supersecret123", "full_name": "A" * 201},
    )
    assert resp.status_code == 422


def test_register_full_name_at_max_length_accepted(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "maxname@example.com", "password": "supersecret123", "full_name": "A" * 200},
    )
    assert resp.status_code == 201


def test_register_password_too_long_rejected(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "longpw@example.com", "password": "a" * 129, "full_name": "A"},
    )
    assert resp.status_code == 422


def test_register_password_at_max_length_accepted(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "maxpw@example.com", "password": "a" * 128, "full_name": "A"},
    )
    assert resp.status_code == 201
