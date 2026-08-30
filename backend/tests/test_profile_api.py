import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.profile import router as profile_router
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash=hash_password("x"), full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash=hash_password("x"), full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    app = FastAPI()
    app.include_router(profile_router, prefix="/api/profile")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user_a, user_b


def test_get_profile_requires_auth(client_and_users):
    client, user_a, user_b = client_and_users
    resp = client.get("/api/profile")
    assert resp.status_code == 401


def test_get_profile_empty_for_new_user(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["data"]["completeness"] == 0


def test_put_profile_creates_and_updates(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put(
        "/api/profile",
        json={"location": "London", "current_role": "Data Scientist", "skills": {"programming": ["Python"]}},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["location"] == "London"
    assert body["completeness"] > 0


def test_put_profile_requires_csrf_header(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put("/api/profile", json={"location": "London"})
    assert resp.status_code == 403


def test_user_cannot_read_another_users_profile(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.put("/api/profile", json={"location": "London"}, headers=CSRF)

    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["data"]["location"] is None
