import logging

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine, get_db


@pytest.fixture()
def real_app_client(monkeypatch, tmp_path):
    # Point the real app at a throwaway SQLite file so this test doesn't
    # touch career_intel.db, then rebuild engine/session against it.
    import app.database as database_module
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    test_db_path = tmp_path / "wiring_test.db"
    test_engine = create_engine(f"sqlite:///{test_db_path}", connect_args={"check_same_thread": False})
    TestSession = sessionmaker(bind=test_engine)

    import app.models.user  # noqa: F401
    import app.models.profile  # noqa: F401
    import app.models.token  # noqa: F401
    import app.models.audit  # noqa: F401

    Base.metadata.create_all(test_engine)

    from app.main import app as fastapi_app

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    client = TestClient(fastapi_app)
    yield client
    fastapi_app.dependency_overrides.clear()


def test_cors_headers_present(real_app_client):
    resp = real_app_client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_security_headers_present(real_app_client):
    resp = real_app_client.get("/api/auth/me")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("permissions-policy") == "geolocation=(), microphone=(), camera=()"


def test_every_response_carries_an_x_request_id_header(real_app_client):
    resp = real_app_client.get("/api/auth/me")
    assert resp.headers.get("x-request-id")


def test_x_request_id_is_echoed_back_when_caller_supplies_one(real_app_client):
    resp = real_app_client.get("/api/auth/me", headers={"X-Request-ID": "caller-supplied-id"})
    assert resp.headers.get("x-request-id") == "caller-supplied-id"


def test_unhandled_exception_is_logged_with_traceback(real_app_client, caplog):
    # get_current_user's first Depends() param is Depends(get_db) -- FastAPI
    # resolves all of a dependency's own Depends() params before that
    # dependency's body ever runs, so a get_db override that raises crashes
    # during dependency resolution on ANY authenticated route, before
    # get_current_user's own "not authenticated" check ever executes. This
    # reliably reaches app.main's catch-all Exception handler, which
    # nothing else in this file actually exercises.
    # A plain (non-generator) override, deliberately NOT shaped like get_db's
    # own `yield`-based one -- FastAPI's dependency-cleanup machinery for
    # yield-dependencies doesn't route an exception raised before the first
    # yield through the app's registered exception handlers the same way a
    # plain dependency's exception does, so a yield-shaped raiser here
    # wouldn't actually reach unhandled_exception_handler.
    def _raising_get_db():
        raise RuntimeError("boom - simulated unhandled failure")

    real_app_client.app.dependency_overrides[get_db] = _raising_get_db
    with caplog.at_level(logging.ERROR):
        resp = real_app_client.get("/api/auth/me")

    assert resp.status_code == 500
    assert resp.json() == {"data": None, "error": {"message": "Internal server error"}}
    error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].exc_info is not None
    assert "boom - simulated unhandled failure" in str(error_records[0].exc_info[1])


def test_unhandled_error_returns_envelope_without_traceback(real_app_client):
    resp = real_app_client.post("/api/auth/register", json={"email": "not-an-email", "password": "x", "full_name": ""})
    assert resp.status_code == 422
    body = resp.json()
    assert body["data"] is None
    assert "Traceback" not in str(body)


def test_login_rate_limited_after_five_attempts(real_app_client):
    for _ in range(5):
        real_app_client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    sixth = real_app_client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert sixth.status_code == 429
    body = sixth.json()
    assert body["data"] is None
    assert "message" in body["error"]


def test_resume_router_is_mounted(real_app_client):
    resp = real_app_client.get("/api/resume")
    assert resp.status_code == 401  # unauthenticated — proves the route exists and is auth-gated,
                                      # not a 404 that would mean the router isn't mounted


def test_job_descriptions_router_is_mounted(real_app_client):
    resp = real_app_client.get("/api/job-descriptions")
    assert resp.status_code == 401  # unauthenticated — proves the route exists and is auth-gated


def test_demo_status_reports_real_providers_by_default(real_app_client):
    resp = real_app_client.get("/api/demo-status")
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"demo_mode": False, "ai_provider": "real", "job_provider": "real"}


def test_demo_status_reports_demo_when_providers_set_to_demo(real_app_client, monkeypatch):
    import app.main as main_module

    monkeypatch.setattr(main_module.settings, "AI_PROVIDER", "demo")
    monkeypatch.setattr(main_module.settings, "JOB_PROVIDER", "demo")
    resp = real_app_client.get("/api/demo-status")
    assert resp.status_code == 200
    assert resp.json() == {"demo_mode": True, "ai_provider": "demo", "job_provider": "demo"}


def test_demo_status_never_exposes_credentials(real_app_client):
    resp = real_app_client.get("/api/demo-status")
    body_text = resp.text.lower()
    assert "key" not in body_text
    assert "secret" not in body_text
    assert "credential" not in body_text


def test_health_liveness_requires_no_auth_and_touches_no_db(real_app_client):
    resp = real_app_client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_readiness_reports_ok_when_database_reachable(real_app_client):
    resp = real_app_client.get("/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "reachable"


def test_health_readiness_reports_503_when_database_unreachable(real_app_client):
    from app.main import app as fastapi_app
    from app.database import get_db

    def _broken_db():
        class _Broken:
            def execute(self, *args, **kwargs):
                raise RuntimeError("connection refused")

        yield _Broken()

    fastapi_app.dependency_overrides[get_db] = _broken_db
    try:
        resp = real_app_client.get("/health/ready")
    finally:
        fastapi_app.dependency_overrides.pop(get_db, None)
    assert resp.status_code == 503
    assert resp.json()["status"] == "unavailable"


def test_request_context_middleware_is_outermost():
    # Starlette's add_middleware() inserts each new middleware at index 0,
    # so app.user_middleware[0] is the LAST-registered one -- which is the
    # OUTERMOST layer (first to run on the way in, last on the way out).
    # request_context must be outermost so request_id_var is set around
    # security_headers too, not just around routing -- confirmed via a
    # real reproduction (a minimal 2-middleware Starlette app) during the
    # code review that caught this: registering request_context BEFORE
    # security_headers (the bug this test guards against) makes it the
    # INNER one instead, the opposite of the comment's claimed invariant.
    from app.main import app

    dispatch_names = [m.kwargs["dispatch"].__name__ for m in app.user_middleware if "dispatch" in m.kwargs]
    assert dispatch_names[0] == "request_context"
    assert "security_headers" in dispatch_names[1:]


def test_jobs_search_route_is_registered_before_job_states_catchall():
    from app.main import app

    paths = [route.path for route in app.routes if hasattr(route, "path")]
    search_index = paths.index("/api/jobs/search")
    catchall_index = paths.index("/api/jobs/{job_id}")
    assert search_index < catchall_index
