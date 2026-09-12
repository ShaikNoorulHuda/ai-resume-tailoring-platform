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


def test_jobs_search_route_is_registered_before_job_states_catchall():
    from app.main import app

    paths = [route.path for route in app.routes if hasattr(route, "path")]
    search_index = paths.index("/api/jobs/search")
    catchall_index = paths.index("/api/jobs/{job_id}")
    assert search_index < catchall_index
