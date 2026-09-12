import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin_analytics import router as admin_analytics_router
from app.core.security import create_access_token, hash_password
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    # created_at is pinned well outside any 7/30/90-day window (rather than
    # left at its utcnow() default) so tests asserting new_users/active_users
    # counts for *other* users added within a test aren't thrown off by these
    # two fixture users also counting as "new" simply because they were
    # inserted moments ago, in the current test run.
    long_ago = utcnow() - timedelta(days=3650)
    regular = User(
        id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U",
        role=UserRole.USER, created_at=long_ago,
    )
    admin = User(
        id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm",
        role=UserRole.ADMIN, created_at=long_ago,
    )
    db_session.add_all([regular, admin])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_analytics_router, prefix="/api/admin")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin


def test_regular_user_forbidden(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/overview")
    assert resp.status_code == 403


def test_overview_rejects_invalid_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=15")
    assert resp.status_code == 422


def test_overview_defaults_to_30_day_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview")
    assert resp.status_code == 200
    assert resp.json()["data"]["window_days"] == 30


def test_overview_counts_users_by_created_and_last_login(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    new_user = User(
        id=str(uuid.uuid4()), email="new@example.com", password_hash=hash_password("x"), full_name="N",
        role=UserRole.USER, created_at=now, last_login_at=now,
    )
    old_user = User(
        id=str(uuid.uuid4()), email="old@example.com", password_hash=hash_password("x"), full_name="O",
        role=UserRole.USER, created_at=now - timedelta(days=40), last_login_at=now - timedelta(days=40),
    )
    db_session.add_all([new_user, old_user])
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    data = resp.json()["data"]
    assert data["total_users"] == 4  # regular, admin, new_user, old_user
    assert data["new_users"] == 1  # only new_user created in last 30 days
    assert data["active_users"] == 1  # only new_user logged in in last 30 days


def test_overview_counts_resume_uploads_in_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Resume(
        id=str(uuid.uuid4()), user_id=regular.id, original_filename="r.pdf", storage_path="r.pdf",
        file_type="pdf", file_size_bytes=1, uploaded_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resume_uploads"] == 1


def test_overview_excludes_resume_upload_outside_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Resume(
        id=str(uuid.uuid4()), user_id=regular.id, original_filename="r.pdf", storage_path="r.pdf",
        file_type="pdf", file_size_bytes=1, uploaded_at=now - timedelta(days=40),
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resume_uploads"] == 0


def test_overview_counts_resumes_generated_in_window(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(ResumeVersion(
        id=str(uuid.uuid4()), user_id=regular.id, job_description_id=str(uuid.uuid4()), version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="r.pdf", created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    assert resp.json()["data"]["resumes_generated"] == 1


def test_overview_usage_event_metrics(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 10, "query": "x"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=False, meta={"result_count": 0, "query": "x", "error": "boom"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_export", provider=None,
                   success=True, meta=None, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="llm_request", provider="anthropic",
                   success=True, meta=None, created_at=now),
        # outside the window — must not count toward anything
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 999, "query": "old"}, created_at=now - timedelta(days=40)),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview?window=30")
    data = resp.json()["data"]
    assert data["jobs_searched"] == 2  # both job_search events, success and failure alike
    assert data["jobs_returned"] == 10  # sum of result_count on successful searches only
    assert data["jobs_exported"] == 1
    assert data["llm_usage"] == 1
    assert data["api_usage"] == 4  # every event_type combined, window-bounded
    assert data["errors"] == 1  # the one success=False row


def test_overview_includes_provider_health(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/overview")
    providers = resp.json()["data"]["providers"]
    provider_ids = {p["id"] for p in providers}
    assert provider_ids == {"adzuna", "anthropic"}
    for p in providers:
        assert set(p.keys()) == {"id", "enabled", "connected", "request_count_24h", "error_count_24h"}
