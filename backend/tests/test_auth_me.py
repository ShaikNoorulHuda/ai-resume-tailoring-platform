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


def test_me_requires_auth(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_user_with_completeness(client):
    client.post("/api/auth/register", json={"email": "me@example.com", "password": "supersecret123", "full_name": "Me"})
    resp = client.get("/api/auth/me")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["email"] == "me@example.com"
    assert body["profile_completeness"] == 0
