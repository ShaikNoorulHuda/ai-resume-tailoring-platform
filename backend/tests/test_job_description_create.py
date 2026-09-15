import uuid

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-create@example.com", password_hash="x", full_name="Creator",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    # This router is mounted standalone (not under app.main) in these tests,
    # so app.main's {"data": None, "error": {"message": ...}} HTTPException
    # handler isn't present by default. Register the same handler here so
    # error responses match what production (app.main, wired in Task 7)
    # actually returns — without hand-rolling the envelope in the route
    # itself (the plan requires routes to `raise HTTPException(...)` only).
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user


def test_create_from_pasted_text(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"text": "We need a backend engineer who loves Python."}, headers=CSRF
    )
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["source"] == "pasted"
    assert body["source_url"] is None
    assert "Python" in body["raw_text"]
    assert body["title"]  # defaulted from the text


def test_create_with_explicit_title_overrides_default(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"title": "Dream Job", "text": "Build things."}, headers=CSRF
    )
    assert resp.json()["data"]["title"] == "Dream Job"


def test_create_requires_auth(client):
    test_client, user = client
    test_client.cookies.clear()
    resp = test_client.post("/api/job-descriptions", json={"text": "x"}, headers=CSRF)
    assert resp.status_code == 401


def test_create_requires_csrf(client):
    test_client, user = client
    resp = test_client.post("/api/job-descriptions", json={"text": "x"})
    assert resp.status_code == 403


def test_create_rejects_oversized_text(client):
    # 422 (schema-level Field(max_length=50_000) on JobDescriptionCreate.text),
    # not the route's own MAX_RAW_TEXT_LENGTH 400 -- pydantic now rejects a
    # too-long `text` before the route body's manual check ever runs. That
    # manual check still guards the URL-fetch path, where the fetched text
    # never passes through this field's validation.
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"text": "x" * 50_001}, headers=CSRF
    )
    assert resp.status_code == 422


def test_create_rejects_oversized_url(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"url": "https://example.com/" + "x" * 2048}, headers=CSRF
    )
    assert resp.status_code == 422


def test_create_rejects_oversized_title(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"title": "x" * 256, "text": "Build things."}, headers=CSRF
    )
    assert resp.status_code == 422


def test_create_accepts_title_at_max_length(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"title": "x" * 255, "text": "Build things."}, headers=CSRF
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["title"] == "x" * 255


def test_create_rejects_neither_text_nor_url(client):
    test_client, user = client
    resp = test_client.post("/api/job-descriptions", json={}, headers=CSRF)
    assert resp.status_code == 422


def test_create_from_url_uses_page_title_and_fetched_text(client, monkeypatch):
    test_client, user = client

    async def fake_fetch(url, *, http_client=None):
        return "Extracted job text.", "Fetched Page Title"

    monkeypatch.setattr("app.api.job_descriptions.fetch_and_extract_text", fake_fetch)

    resp = test_client.post("/api/job-descriptions", json={"url": "https://example.com/job"}, headers=CSRF)
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["source"] == "url"
    assert body["source_url"] == "https://example.com/job"
    assert body["raw_text"] == "Extracted job text."
    assert body["title"] == "Fetched Page Title"


def test_create_with_job_id_is_idempotent(client, db_session):
    test_client, user = client
    from app.models.job import Job

    job = Job(
        source="adzuna", external_id="bridge-1", title="Engineer", company="Acme",
        location="London", description="D", url="u",
    )
    db_session.add(job)
    db_session.commit()

    first = test_client.post(
        "/api/job-descriptions", json={"title": "Engineer at Acme", "text": "D", "job_id": job.id}, headers=CSRF
    )
    second = test_client.post(
        "/api/job-descriptions", json={"title": "Engineer at Acme", "text": "D", "job_id": job.id}, headers=CSRF
    )

    assert first.json()["data"]["id"] == second.json()["data"]["id"]

    from app.models.job_description import JobDescription

    assert db_session.query(JobDescription).filter_by(job_id=job.id, user_id=user.id).count() == 1


def test_create_from_url_surfaces_fetch_failure_as_400(client, monkeypatch):
    test_client, user = client

    from app.core.url_fetch import UrlFetchError

    async def fake_fetch(url, *, http_client=None):
        raise UrlFetchError("That URL points to a non-public address and can't be fetched")

    monkeypatch.setattr("app.api.job_descriptions.fetch_and_extract_text", fake_fetch)

    resp = test_client.post("/api/job-descriptions", json={"url": "http://169.254.169.254/"}, headers=CSRF)
    assert resp.status_code == 400
    assert "non-public" in resp.json()["error"]["message"]
