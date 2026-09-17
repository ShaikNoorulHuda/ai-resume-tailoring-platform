import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.search_history import router as search_history_router
from app.core.security import create_access_token
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.user import User, UserRole
from app.models.usage_event import UsageEvent


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="history@example.com", password_hash="x", full_name="H", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="O", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()

    app = FastAPI()
    app.include_router(search_history_router, prefix="/api/search-history")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user, other, db_session


def _event(db_session, user_id, **overrides):
    defaults = dict(
        id=str(uuid.uuid4()), user_id=user_id, event_type="job_search", provider="adzuna",
        success=True, meta={"result_count": 1, "query": "engineer"}, created_at=utcnow(),
    )
    defaults.update(overrides)
    event = UsageEvent(**defaults)
    db_session.add(event)
    db_session.commit()
    return event


def test_lists_only_the_current_users_job_search_events(app_client):
    client, user, other, db_session = app_client
    _event(db_session, user.id)
    _event(db_session, other.id)
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/search-history")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body) == 1


def test_excludes_non_job_search_event_types(app_client):
    client, user, other, db_session = app_client
    _event(db_session, user.id, event_type="llm_request")
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/search-history")
    assert resp.json()["data"] == []


def test_orders_newest_first(app_client):
    client, user, other, db_session = app_client
    from datetime import timedelta

    older = _event(db_session, user.id, meta={"query": "old"}, created_at=utcnow() - timedelta(days=1))
    newer = _event(db_session, user.id, meta={"query": "new"}, created_at=utcnow())

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/search-history")
    body = resp.json()["data"]
    assert [row["params"]["keywords"] for row in body] == ["new", "old"]


def test_reconstructs_full_params_for_rerun(app_client):
    client, user, other, db_session = app_client
    _event(
        db_session, user.id,
        meta={
            "result_count": 3, "query": "data scientist", "location": "London",
            "locations": ["Manchester"], "country": "gb", "salary_min": 50000, "salary_max": 90000,
            "job_type": ["full_time"], "posted_within_days": 7, "remote_types": ["remote"],
            "experience_levels": ["senior"], "companies": ["Acme"], "skills": ["Python"],
            "industries": ["fintech"],
        },
    )
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/search-history")
    row = resp.json()["data"][0]
    assert row["success"] is True
    assert row["result_count"] == 3
    assert row["params"] == {
        "keywords": "data scientist", "location": "London", "locations": ["Manchester"], "country": "gb",
        "salary_min": 50000, "salary_max": 90000, "job_type": ["full_time"], "posted_within_days": 7,
        "remote_types": ["remote"], "experience_levels": ["senior"], "companies": ["Acme"],
        "skills": ["Python"], "industries": ["fintech"],
    }


def test_handles_missing_optional_meta_fields_gracefully(app_client):
    """A UsageEvent recorded before this feature existed (or any future
    caller with a sparser meta dict) must still serialize, not 500."""
    client, user, other, db_session = app_client
    _event(db_session, user.id, meta={"result_count": 1, "query": "engineer"})
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/search-history")
    assert resp.status_code == 200
    row = resp.json()["data"][0]
    assert row["params"]["locations"] == []
    assert row["params"]["country"] == "gb"
    assert row["params"]["salary_min"] is None


def test_includes_failed_searches_with_their_error(app_client):
    client, user, other, db_session = app_client
    _event(db_session, user.id, success=False, meta={"result_count": 0, "query": "x", "error": "Adzuna returned status 401"})
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/search-history")
    row = resp.json()["data"][0]
    assert row["success"] is False
    assert row["error"] == "Adzuna returned status 401"


def test_requires_authentication(app_client):
    client, user, other, db_session = app_client
    resp = client.get("/api/search-history")
    assert resp.status_code == 401
