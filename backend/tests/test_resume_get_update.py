import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session, tmp_path):
    user_a = User(
        id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER
    )
    user_b = User(
        id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER
    )
    db_session.add_all([user_a, user_b])
    db_session.commit()

    resume_a = Resume(
        user_id=user_a.id,
        original_filename="a_resume.pdf",
        storage_path="a.pdf",
        file_type="pdf",
        file_size_bytes=100,
        structured_profile={"summary": "A's summary"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume_a)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    return client, user_a, user_b


def test_get_returns_null_data_when_no_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json() == {"data": None, "error": None}


def test_get_returns_the_owners_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json()["data"]["structured_profile"]["summary"] == "A's summary"


def test_get_does_not_leak_another_users_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json()["data"] is None


def test_put_updates_structured_profile_and_clears_provenance(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put(
        "/api/resume",
        json={"structured_profile": {"summary": "A's edited summary"}},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == "A's edited summary"
    assert body["field_provenance"] is None


def test_put_requires_csrf(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put("/api/resume", json={"structured_profile": {"summary": "x"}})
    assert resp.status_code == 403


def test_put_404s_when_no_resume_exists(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.put(
        "/api/resume",
        json={"structured_profile": {"summary": "New"}},
        headers=CSRF,
    )
    assert resp.status_code == 404
