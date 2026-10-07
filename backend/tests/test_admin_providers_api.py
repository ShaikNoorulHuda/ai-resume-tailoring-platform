import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin_providers import router as admin_providers_router
from app.core.job_provider import AdzunaProvider, JobProviderError
from app.core.llm_provider import AnthropicProvider
from app.core.security import create_access_token, hash_password
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.provider_settings import ProviderSettings
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    regular = User(
        id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U", role=UserRole.USER
    )
    admin = User(
        id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm", role=UserRole.ADMIN
    )
    db_session.add_all([regular, admin])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_providers_router, prefix="/api/admin/providers")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin


def test_regular_user_forbidden(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 403


def test_admin_lists_every_provider(client_and_users):
    """Seeds nothing (relies on get_or_create self-heal), asserts every
    known provider is listed, job providers first."""
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert [p["id"] for p in data] == ["adzuna", "demo-jobs", "anthropic", "ollama", "demo-ai"]
    assert {p["id"]: p["kind"] for p in data} == {
        "adzuna": "job", "demo-jobs": "job", "anthropic": "llm", "ollama": "llm", "demo-ai": "llm",
    }


@pytest.mark.parametrize(
    ("ai_provider", "job_provider", "expected_active"),
    [
        ("anthropic", "adzuna", {"anthropic", "adzuna"}),
        ("ollama", "demo", {"ollama", "demo-jobs"}),
        ("demo", "demo", {"demo-ai", "demo-jobs"}),
    ],
)
def test_list_marks_env_selected_providers_active(client_and_users, monkeypatch, ai_provider, job_provider, expected_active):
    import app.core.provider_settings as provider_settings_module

    monkeypatch.setattr(provider_settings_module.settings, "AI_PROVIDER", ai_provider)
    monkeypatch.setattr(provider_settings_module.settings, "JOB_PROVIDER", job_provider)
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    data = client.get("/api/admin/providers").json()["data"]
    assert {p["id"] for p in data if p["active"]} == expected_active


def test_list_demo_and_ollama_connected_without_credentials(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    data = {p["id"]: p for p in client.get("/api/admin/providers").json()["data"]}
    assert data["demo-jobs"]["connected"] is True
    assert data["demo-ai"]["connected"] is True
    assert data["ollama"]["connected"] is True  # OLLAMA_BASE_URL has a default


def test_list_ollama_config_shows_env_model_and_demo_has_no_config(client_and_users):
    from app.config import settings

    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    data = {p["id"]: p for p in client.get("/api/admin/providers").json()["data"]}
    assert data["ollama"]["config"]["model"] == settings.OLLAMA_MODEL
    assert data["ollama"]["config"]["temperature"] == settings.OLLAMA_TEMPERATURE
    assert data["demo-ai"]["config"] is None
    assert data["demo-jobs"]["config"] is None


def test_list_reflects_disabled_flag(client_and_users, db_session):
    """Pre-seed ProviderSettings(id="adzuna", kind="job", enabled=False),
    asserts that row's "enabled": false in the response."""
    client, regular, admin = client_and_users
    db_session.add(ProviderSettings(id="adzuna", kind="job", enabled=False, config=None))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    adzuna = next((p for p in data if p["id"] == "adzuna"), None)
    assert adzuna is not None
    assert adzuna["enabled"] is False


def test_list_connected_reflects_env_credentials(client_and_users, monkeypatch):
    """Monkeypatch settings.ADZUNA_APP_ID to "" / None, asserts "connected": false
    for adzuna (and true when both env vars set)."""
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    # Import the settings object that the route uses
    from app import config

    # Test with credentials disabled
    monkeypatch.setattr(config.settings, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(config.settings, "ADZUNA_APP_KEY", "")
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    adzuna = next((p for p in data if p["id"] == "adzuna"), None)
    assert adzuna["connected"] is False

    # Test with credentials enabled
    monkeypatch.setattr(config.settings, "ADZUNA_APP_ID", "test-app-id")
    monkeypatch.setattr(config.settings, "ADZUNA_APP_KEY", "test-app-key")
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    adzuna = next((p for p in data if p["id"] == "adzuna"), None)
    assert adzuna["connected"] is True


def test_list_includes_24h_request_and_error_counts(client_and_users, db_session):
    """Insert UsageEvent rows: 2 provider="adzuna", event_type="job_search",
    success=True; 1 success=False; and one more with created_at set to 25 hours ago
    (outside the window). Assert request_count_24h == 3 (the 2 + the 1 failure all
    count toward *request* count), error_count_24h == 1, and the 25h-old row is
    excluded from both."""
    client, regular, admin = client_and_users

    now = utcnow()
    old_time = now - timedelta(hours=25)

    # 2 successful requests
    db_session.add(UsageEvent(provider="adzuna", event_type="job_search", success=True, created_at=now))
    db_session.add(UsageEvent(provider="adzuna", event_type="job_search", success=True, created_at=now))
    # 1 failed request (still counts toward request_count)
    db_session.add(UsageEvent(provider="adzuna", event_type="job_search", success=False, created_at=now))
    # 1 request outside the 24h window (should be excluded)
    db_session.add(UsageEvent(provider="adzuna", event_type="job_search", success=True, created_at=old_time))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    adzuna = next((p for p in data if p["id"] == "adzuna"), None)
    assert adzuna["request_count_24h"] == 3
    assert adzuna["error_count_24h"] == 1


def test_list_last_success_and_last_error_are_unbounded_by_time_window(client_and_users, db_session):
    """A success row 48h old (outside the 24h window) still populates last_success_at;
    a failure row's meta.error populates last_error."""
    client, regular, admin = client_and_users

    now = utcnow()
    old_success_time = now - timedelta(hours=48)
    old_error_time = now - timedelta(hours=30)

    # A success 48h ago (outside 24h window but should still show in last_success_at)
    db_session.add(UsageEvent(provider="adzuna", event_type="job_search", success=True, created_at=old_success_time))
    # A failure 30h ago with error metadata
    db_session.add(
        UsageEvent(
            provider="adzuna",
            event_type="job_search",
            success=False,
            meta={"error": "API timeout"},
            created_at=old_error_time,
        )
    )
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    adzuna = next((p for p in data if p["id"] == "adzuna"), None)
    assert adzuna["last_success_at"] is not None
    assert adzuna["last_error"] == "API timeout"
    assert adzuna["last_error_at"] is not None


def test_list_anthropic_config_shows_effective_model_default(client_and_users):
    """No config set, asserts config.model == settings.ANTHROPIC_MODEL (the
    fallback, not null)."""
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/providers")
    assert resp.status_code == 200
    data = resp.json()["data"]
    anthropic = next((p for p in data if p["id"] == "anthropic"), None)
    assert anthropic["config"] is not None
    assert "model" in anthropic["config"]

    from app.config import settings

    assert anthropic["config"]["model"] == settings.ANTHROPIC_MODEL


def test_patch_enables_and_disables(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    resp = client.patch("/api/admin/providers/adzuna", json={"enabled": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["enabled"] is False

    resp = client.get("/api/admin/providers")
    adzuna = next(p for p in resp.json()["data"] if p["id"] == "adzuna")
    assert adzuna["enabled"] is False

    resp = client.patch("/api/admin/providers/adzuna", json={"enabled": True}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["enabled"] is True

    resp = client.get("/api/admin/providers")
    adzuna = next(p for p in resp.json()["data"] if p["id"] == "adzuna")
    assert adzuna["enabled"] is True


def test_patch_unknown_id_404s(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch("/api/admin/providers/bogus", json={"enabled": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_patch_requires_csrf_header(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch("/api/admin/providers/adzuna", json={"enabled": False})
    assert resp.status_code == 403


def test_patch_requires_at_least_one_field(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch("/api/admin/providers/adzuna", json={}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_patch_anthropic_config_fields(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    payload = {
        "model": "claude-x",
        "temperature": 0.5,
        "max_tokens_cap": 100,
        "retry_count": 2,
        "timeout_seconds": 5.0,
    }
    resp = client.patch("/api/admin/providers/anthropic", json=payload, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    resp = client.get("/api/admin/providers")
    anthropic = next(p for p in resp.json()["data"] if p["id"] == "anthropic")
    for key, value in payload.items():
        assert anthropic["config"][key] == value


def test_patch_ollama_config_fields(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    payload = {"model": "llama3.2:1b", "temperature": 0.4, "timeout_seconds": 120.0}
    resp = client.patch("/api/admin/providers/ollama", json=payload, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    for key, value in payload.items():
        assert resp.json()["data"]["config"][key] == value


def test_patch_demo_ai_ignores_config_fields_but_toggles(client_and_users, db_session):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    resp = client.patch(
        "/api/admin/providers/demo-ai", json={"enabled": False, "model": "ignored"}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["enabled"] is False
    assert resp.json()["data"]["config"] is None
    assert db_session.get(ProviderSettings, "demo-ai").config is None


def test_patch_adzuna_ignores_config_fields(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    resp = client.patch(
        "/api/admin/providers/adzuna", json={"enabled": False, "model": "ignored"}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["config"] is None


def test_patch_writes_audit_log(client_and_users, db_session):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    resp = client.patch(
        "/api/admin/providers/anthropic", json={"model": "claude-x", "temperature": 0.5}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200

    audit = db_session.query(AuditLog).filter_by(
        action="admin_provider_update", target_type="provider", target_id="anthropic"
    ).one()
    assert set(audit.meta.keys()) == {"model", "temperature"}


def test_patch_sets_updated_by_user_id(client_and_users, db_session):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    resp = client.patch("/api/admin/providers/adzuna", json={"enabled": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    row = db_session.get(ProviderSettings, "adzuna")
    assert row.updated_by_user_id == admin.id


def test_test_endpoint_success_returns_latency(client_and_users, monkeypatch):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    async def fake_search(self, params, **kwargs):
        return None

    monkeypatch.setattr(AdzunaProvider, "search", fake_search)

    resp = client.post("/api/admin/providers/adzuna/test", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["success"] is True
    assert isinstance(data["latency_ms"], int)
    assert data["latency_ms"] >= 0
    assert data["error"] is None


def test_test_endpoint_failure_returns_error_not_500(client_and_users, monkeypatch):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    async def fake_search(self, params, **kwargs):
        raise JobProviderError("boom")

    monkeypatch.setattr(AdzunaProvider, "search", fake_search)

    resp = client.post("/api/admin/providers/adzuna/test", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["success"] is False
    assert data["error"] == "boom"
    assert isinstance(data["latency_ms"], int)


def test_test_endpoint_works_when_provider_disabled(client_and_users, db_session, monkeypatch):
    client, regular, admin = client_and_users
    db_session.add(ProviderSettings(id="anthropic", kind="llm", enabled=False, config=None))
    db_session.commit()
    client.cookies.set("access_token", create_access_token(admin.id))

    async def fake_complete(self, *, system, user, max_tokens=1024):
        return "hi"

    monkeypatch.setattr(AnthropicProvider, "complete", fake_complete)

    resp = client.post("/api/admin/providers/anthropic/test", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["success"] is True
    assert data["error"] is None

    # The disabled flag itself must be untouched by testing it.
    row = db_session.get(ProviderSettings, "anthropic")
    assert row.enabled is False


def test_test_endpoint_ollama_uses_ollama_provider_with_admin_config(client_and_users, db_session, monkeypatch):
    from app.core.llm_provider import OllamaProvider

    db_session.add(ProviderSettings(id="ollama", kind="llm", enabled=True, config={"model": "tiny"}))
    db_session.commit()
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    seen = {}

    async def fake_complete(self, *, system, user, max_tokens=1024, json_mode=False):
        seen["model"] = self._model
        return "hi"

    monkeypatch.setattr(OllamaProvider, "complete", fake_complete)

    resp = client.post("/api/admin/providers/ollama/test", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["success"] is True
    assert seen["model"] == "tiny"


def test_test_endpoint_ollama_unreachable_reports_error(client_and_users, monkeypatch):
    from app.core.llm_provider import OllamaProvider

    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    async def fake_complete(self, *, system, user, max_tokens=1024, json_mode=False):
        raise ConnectionError("connection refused")

    monkeypatch.setattr(OllamaProvider, "complete", fake_complete)

    data = client.post("/api/admin/providers/ollama/test", headers=CSRF_HEADERS).json()["data"]
    assert data["success"] is False
    assert data["error"] == "connection refused"


@pytest.mark.parametrize("provider_id", ["demo-ai", "demo-jobs"])
def test_test_endpoint_demo_providers_succeed_offline(client_and_users, provider_id):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    data = client.post(f"/api/admin/providers/{provider_id}/test", headers=CSRF_HEADERS).json()["data"]
    assert data["success"] is True, data["error"]


def test_test_endpoint_records_usage_event(client_and_users, db_session, monkeypatch):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))

    async def fake_search(self, params, **kwargs):
        return None

    monkeypatch.setattr(AdzunaProvider, "search", fake_search)

    resp = client.post("/api/admin/providers/adzuna/test", headers=CSRF_HEADERS)
    assert resp.status_code == 200

    event = (
        db_session.query(UsageEvent)
        .filter_by(event_type="provider_test", provider="adzuna")
        .one()
    )
    assert event.success is True
    assert event.user_id == admin.id


def test_test_endpoint_unknown_id_404s(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.post("/api/admin/providers/bogus/test", headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_test_endpoint_requires_csrf_header(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.post("/api/admin/providers/adzuna/test")
    assert resp.status_code == 403


def test_test_endpoint_regular_user_forbidden(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.post("/api/admin/providers/adzuna/test", headers=CSRF_HEADERS)
    assert resp.status_code == 403
