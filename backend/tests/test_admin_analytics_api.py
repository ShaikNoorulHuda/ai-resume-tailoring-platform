import uuid
from datetime import timedelta
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin_analytics import router as admin_analytics_router
from app.core.security import create_access_token, hash_password
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.job import Job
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


def test_overview_providers_are_the_env_selected_ones(client_and_users, monkeypatch):
    import app.core.provider_settings as provider_settings_module

    monkeypatch.setattr(provider_settings_module.settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(provider_settings_module.settings, "JOB_PROVIDER", "demo")
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    providers = client.get("/api/admin/overview").json()["data"]["providers"]
    assert [p["id"] for p in providers] == ["demo-jobs", "ollama"]


def test_analytics_rejects_invalid_window(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=15")
    assert resp.status_code == 422


def test_analytics_returns_all_nine_datasets(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics")
    data = resp.json()["data"]
    expected_keys = {
        "window_days", "users_over_time", "resume_generations", "job_searches", "jobs_discovered",
        "most_searched_roles", "most_searched_locations", "job_sources", "ai_usage", "error_rates",
    }
    assert set(data.keys()) == expected_keys


def test_analytics_users_over_time_counts_new_users_per_bucket(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(User(
        id=str(uuid.uuid4()), email="fresh@example.com", password_hash=hash_password("x"), full_name="F",
        role=UserRole.USER, created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["users_over_time"]
    # regular/admin are pinned to created_at=long_ago by the client_and_users
    # fixture (3650 days ago, well outside any 7/30/90-day window) precisely
    # so they don't count as "new" here — only "fresh" falls inside the window.
    assert sum(p["value"] for p in points) == 1


def test_analytics_jobs_discovered_uses_job_first_seen_at(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(Job(
        id=str(uuid.uuid4()), source="adzuna", external_id="ext-1", title="Engineer", company="Acme",
        location="London", description="d", requirements=[], skills=[], url="http://x", first_seen_at=now, last_seen_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["jobs_discovered"]
    assert sum(p["value"] for p in points) == 1


def test_analytics_most_searched_roles_from_query_meta(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 1, "query": "Data Scientist", "location": "London"}, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta={"result_count": 1, "query": "data scientist", "location": "london"}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    roles = resp.json()["data"]["most_searched_roles"]
    locations = resp.json()["data"]["most_searched_locations"]
    assert roles[0] == {"label": "data scientist", "value": 2}
    assert locations[0] == {"label": "london", "value": 2}


def test_analytics_job_sources_grouped_by_provider(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add(UsageEvent(
        id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
        success=True, meta={"result_count": 1, "query": "x"}, created_at=now,
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    sources = resp.json()["data"]["job_sources"]
    assert sources == [{"label": "adzuna", "value": 1}]


def test_analytics_error_rates_reflects_failure_ratio(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=True, meta=None, created_at=now),
        UsageEvent(id=str(uuid.uuid4()), user_id=regular.id, event_type="job_search", provider="adzuna",
                   success=False, meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/analytics?window=7")
    points = resp.json()["data"]["error_rates"]
    assert sum(p["value"] for p in points) == 0.5


def test_audit_log_lists_rows_newest_first(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_user_update", target_type="user",
                  target_id=regular.id, meta={"role": {"from": "USER", "to": "ADMIN"}}, created_at=now - timedelta(hours=1)),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_provider_update", target_type="provider",
                  target_id="adzuna", meta={"enabled": {"from": True, "to": False}}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log")
    data = resp.json()["data"]
    assert data["total"] == 2
    assert data["page"] == 1
    assert data["page_size"] == 25
    assert data["rows"][0]["action"] == "admin_provider_update"  # newest first
    assert data["rows"][0]["email"] == admin.email
    assert data["rows"][1]["action"] == "admin_user_update"


def test_audit_log_filters_by_actor(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
        AuditLog(id=str(uuid.uuid4()), user_id=regular.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get(f"/api/admin/audit-log?actor={regular.id}")
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["rows"][0]["user_id"] == regular.id


def test_audit_log_filters_by_action(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None, meta=None, created_at=now),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="admin_user_delete", target_type="user",
                  target_id=regular.id, meta={}, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log?action=admin_user_delete")
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["rows"][0]["action"] == "admin_user_delete"


def test_audit_log_filters_by_date_range(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    db_session.add_all([
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now - timedelta(days=10)),
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    # The raw isoformat() string contains "+00:00" (utcnow() is timezone-aware);
    # a literal "+" in a query string decodes as a space during parsing, so it
    # must be percent-encoded here or FastAPI rejects it as an invalid datetime.
    resp = client.get(f"/api/admin/audit-log?from_={quote((now - timedelta(days=1)).isoformat())}")
    data = resp.json()["data"]
    assert data["total"] == 1


def test_audit_log_to_date_is_inclusive_of_whole_day(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    same_day = now.date().isoformat()
    db_session.add_all([
        # created today — must be included by from=today, to=today
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now),
        # created yesterday — must be excluded
        AuditLog(id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
                  meta=None, created_at=now - timedelta(days=1)),
    ])
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get(f"/api/admin/audit-log?from_={same_day}&to={same_day}")
    data = resp.json()["data"]
    assert data["total"] == 1


def test_audit_log_paginates(client_and_users, db_session):
    client, regular, admin = client_and_users
    now = utcnow()
    for i in range(30):
        db_session.add(AuditLog(
            id=str(uuid.uuid4()), user_id=admin.id, action="login", target_type=None, target_id=None,
            meta=None, created_at=now - timedelta(minutes=i),
        ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    page1 = client.get("/api/admin/audit-log?page=1").json()["data"]
    page2 = client.get("/api/admin/audit-log?page=2").json()["data"]
    assert len(page1["rows"]) == 25
    assert len(page2["rows"]) == 5
    assert page1["total"] == 30
    assert {r["id"] for r in page1["rows"]}.isdisjoint({r["id"] for r in page2["rows"]})


def test_audit_log_row_with_no_actor_has_null_email(client_and_users, db_session):
    client, regular, admin = client_and_users
    db_session.add(AuditLog(
        id=str(uuid.uuid4()), user_id=None, action="login", target_type=None, target_id=None,
        meta=None, created_at=utcnow(),
    ))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/audit-log")
    row = resp.json()["data"]["rows"][0]
    assert row["user_id"] is None
    assert row["email"] is None
