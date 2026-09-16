import io
import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy.orm import sessionmaker

from app.api.job_imports import router as job_imports_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.import_batch import ImportBatch
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


def _xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SAMPLE = _xlsx_bytes([
    ["Company", "Job Role", "Full Job Description"],
    ["Company A", "AI Engineer", "Build AI systems."],
])


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="route@example.com", password_hash="x", full_name="R", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler
    from fastapi import HTTPException
    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_preview_route_returns_mapping_without_persisting(app_client):
    client, user, db_session = app_client
    resp = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["mapping"]["title"] == "Job Role"
    assert body["total_rows"] == 1
    assert db_session.query(Job).count() == 0


def test_confirm_route_persists_and_returns_batch(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]

    resp = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["valid_rows"] == 1
    assert body["status"] == "done"
    assert db_session.query(ImportBatch).count() == 1


def test_list_imports_route_reports_done_status_after_confirm(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]
    client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    )

    resp = client.get("/api/jobs/imports")
    assert resp.status_code == 200
    batches = resp.json()["data"]
    assert len(batches) == 1
    assert batches[0]["status"] == "done"


def test_get_import_route_reports_done_status_after_confirm(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]
    confirm_body = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    ).json()["data"]

    resp = client.get(f"/api/jobs/imports/{confirm_body['id']}")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "done"


def test_confirm_route_requires_csrf_header(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]

    resp = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
    )
    assert resp.status_code == 403


def test_preview_rejects_unsupported_extension(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/import", files={"file": ("jobs.txt", b"hi", "text/plain")})
    assert resp.status_code == 400


def test_confirm_requires_authentication():
    from fastapi import FastAPI as _FastAPI
    app = _FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    client = TestClient(app)
    resp = client.post("/api/jobs/import", files={"file": ("jobs.xlsx", SAMPLE, "application/octet-stream")})
    assert resp.status_code == 401


class _FakeBulkLLM:
    """Deterministic, network-free stand-in for get_llm_provider_for_background
    -- these route tests run run_analyze_batch inline (TestClient executes
    BackgroundTasks before returning the response), so a real AnthropicProvider
    would otherwise attempt a genuine network call with no API key."""

    async def complete(self, *, system, user, max_tokens=1024):
        return json.dumps({
            "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


def _patch_bulk_ops(monkeypatch, db_session, llm=None):
    """run_analyze_batch opens its OWN session via SessionLocal, which by
    default is bound to app.database's real engine -- a different
    in-memory SQLite database than this test's db_session fixture (and one
    that never had Base.metadata.create_all run against it). Point it at a
    fresh sessionmaker bound to the SAME shared (StaticPool, in-memory)
    engine as this fixture instead of the literal db_session object --
    run_analyze_batch's own `finally: db.close()` would otherwise detach
    every object this test app's `get_db` override (also db_session,
    line 44) depends on for the rest of the request/test. Same technique
    test_bulk_ops.py uses."""
    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: llm or _FakeBulkLLM())


def _confirm_sample(client):
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]
    return client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    ).json()["data"]


def test_analyze_route_starts_a_bulk_operation_and_analyzes_the_job(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)

    resp = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] in ("running", "done")
    assert data["total"] == 1

    job = db_session.query(Job).filter(Job.import_batch_id == batch["id"]).one()
    assert job.analysis is not None


def test_analyze_route_404s_on_another_users_batch(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    resp = client.post("/api/jobs/imports/nonexistent-id/analyze", headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_analyze_route_requires_csrf_header(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)
    resp = client.post(f"/api/jobs/imports/{batch['id']}/analyze")
    assert resp.status_code == 403


def test_analyze_route_only_sees_own_jobs_not_another_users_import(app_client, monkeypatch):
    """A batch id that belongs to another user must 404 -- this route must
    never let one user kick off analysis over another user's private
    import."""
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="O", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()

    from app.core.job_import_service import confirm_import
    other_batch = confirm_import(db_session, other.id, "jobs.xlsx", SAMPLE, {
        "company": "Company", "title": "Job Role", "description": "Full Job Description",
    })

    resp = client.post(f"/api/jobs/imports/{other_batch.id}/analyze", headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_get_bulk_operation_route_returns_progress(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)
    op_id = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS).json()["data"]["id"]

    resp = client.get(f"/api/jobs/bulk-operations/{op_id}")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["id"] == op_id
    assert data["status"] == "done"
    assert data["processed_count"] == 1
    assert data["failed_count"] == 0


def test_get_bulk_operation_404s_for_another_users_operation(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)
    op_id = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS).json()["data"]["id"]

    other = User(id=str(uuid.uuid4()), email="peek@example.com", password_hash="x", full_name="P", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(other.id))

    resp = client.get(f"/api/jobs/bulk-operations/{op_id}")
    assert resp.status_code == 404


def test_retry_failed_route_requeues_only_failed_jobs(app_client, monkeypatch):
    client, user, db_session = app_client

    class _AlwaysFailLLM:
        async def complete(self, **kwargs):
            raise RuntimeError("LLM down")

    _patch_bulk_ops(monkeypatch, db_session, llm=_AlwaysFailLLM())
    batch = _confirm_sample(client)
    first_id = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS).json()["data"]["id"]
    # The initial POST's own response body is serialized before
    # BackgroundTasks run (see the module docstring note on TestClient
    # timing), so it always reads processed_count=0/failed_count=0 -- a
    # follow-up GET, issued only after that POST call has fully returned
    # (meaning the background task has already completed), is what reads
    # the real post-analysis counts.
    first = client.get(f"/api/jobs/bulk-operations/{first_id}").json()["data"]
    assert first["failed_count"] == 1
    assert len(first["failed_job_ids"]) == 1

    # Now let retry succeed, and confirm only the previously-failed job is retried.
    _patch_bulk_ops(monkeypatch, db_session)
    resp = client.post(
        f"/api/jobs/imports/{batch['id']}/retry-failed?op_id={first['id']}", headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    retry_id = resp.json()["data"]["id"]
    retry_data = client.get(f"/api/jobs/bulk-operations/{retry_id}").json()["data"]
    assert retry_data["total"] == 1
    assert retry_data["processed_count"] == 1
    assert retry_data["failed_count"] == 0

    job = db_session.query(Job).filter(Job.import_batch_id == batch["id"]).one()
    assert job.analysis is not None


def test_retry_failed_route_404s_when_no_failed_jobs(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)
    first_id = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS).json()["data"]["id"]
    first = client.get(f"/api/jobs/bulk-operations/{first_id}").json()["data"]
    assert first["failed_count"] == 0

    resp = client.post(
        f"/api/jobs/imports/{batch['id']}/retry-failed?op_id={first['id']}", headers=CSRF_HEADERS
    )
    assert resp.status_code == 404


def test_retry_failed_route_requires_csrf_header(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)
    first = client.post(f"/api/jobs/imports/{batch['id']}/analyze", headers=CSRF_HEADERS).json()["data"]

    resp = client.post(f"/api/jobs/imports/{batch['id']}/retry-failed?op_id={first['id']}")
    assert resp.status_code == 403


class _FakeBulkTailorLLM:
    """Deterministic, network-free stand-in for get_llm_provider_for_background
    -- see _FakeBulkLLM's docstring above; same reasoning, for the tailor
    pipeline's two distinct prompt shapes (JD analysis + resume tailoring)."""

    async def complete(self, *, system, user, max_tokens=1024):
        if "resume tailoring assistant" in system.lower():
            return json.dumps({
                "summary": None, "experience_order": [], "experience_descriptions": {},
                "education_order": [], "projects_order": [], "projects_descriptions": {}, "skills": {},
            })
        return json.dumps({
            "required_skills": [], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
        })


class _FakeBulkTailorStorage:
    def save(self, content, extension):
        return f"fake/{extension}"


def _patch_bulk_tailor(monkeypatch, db_session, llm=None, storage=None):
    """run_tailor_batch opens its OWN session via SessionLocal -- point it at
    a fresh sessionmaker bound to the SAME shared (StaticPool, in-memory)
    engine as this fixture's db_session, never the literal db_session
    object, so its own `finally: db.close()` can't detach this fixture's
    objects out from under the rest of the test. Same technique as
    _patch_bulk_ops above."""
    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr(
        "app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: llm or _FakeBulkTailorLLM()
    )
    monkeypatch.setattr("app.core.bulk_tailor.get_storage_for_background", lambda: storage or _FakeBulkTailorStorage())


def test_tailor_bulk_excludes_jobs_not_visible_to_caller(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_tailor(monkeypatch, db_session)

    mine = Job(
        source=f"external:{user.id}", external_id="tb1", title="Engineer", company="Acme",
        location="London", description="D", url="u1", imported_by_user_id=user.id,
    )
    others = Job(
        source="external:someone-else", external_id="tb2", title="Engineer", company="Acme",
        location="London", description="D", url="u2", imported_by_user_id="someone-else",
    )
    db_session.add_all([mine, others])
    db_session.commit()

    resp = client.post(
        "/api/jobs/tailor-bulk", json={"job_ids": [mine.id, others.id]}, headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["total"] == 1


def test_tailor_bulk_404s_when_no_jobs_visible(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_tailor(monkeypatch, db_session)

    others = Job(
        source="external:someone-else", external_id="tb3", title="Engineer", company="Acme",
        location="London", description="D", url="u3", imported_by_user_id="someone-else",
    )
    db_session.add(others)
    db_session.commit()

    resp = client.post("/api/jobs/tailor-bulk", json={"job_ids": [others.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 400


def test_tailor_bulk_requires_csrf_header(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_tailor(monkeypatch, db_session)

    mine = Job(
        source=f"external:{user.id}", external_id="tb4", title="Engineer", company="Acme",
        location="London", description="D", url="u4", imported_by_user_id=user.id,
    )
    db_session.add(mine)
    db_session.commit()

    resp = client.post("/api/jobs/tailor-bulk", json={"job_ids": [mine.id]})
    assert resp.status_code == 403


def test_tailor_bulk_creates_resume_version_for_visible_job(app_client, monkeypatch):
    from app.models.resume import Resume
    from app.models.resume_version import ResumeVersion

    client, user, db_session = app_client
    _patch_bulk_tailor(monkeypatch, db_session)

    db_session.add(Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=1, structured_profile={"experience": [], "education": [], "projects": [], "skills": {}},
    ))
    mine = Job(
        source=f"external:{user.id}", external_id="tb5", title="Engineer", company="Acme",
        location="London", description="D", url="u5", imported_by_user_id=user.id,
    )
    db_session.add(mine)
    db_session.commit()

    resp = client.post("/api/jobs/tailor-bulk", json={"job_ids": [mine.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    op_id = resp.json()["data"]["id"]

    op_data = client.get(f"/api/jobs/bulk-operations/{op_id}").json()["data"]
    assert op_data["processed_count"] == 1
    assert op_data["failed_count"] == 0
    assert db_session.query(ResumeVersion).filter_by(user_id=user.id).count() == 1


def test_get_import_route_includes_job_list(app_client, monkeypatch):
    client, user, db_session = app_client
    _patch_bulk_ops(monkeypatch, db_session)
    batch = _confirm_sample(client)

    resp = client.get(f"/api/jobs/imports/{batch['id']}")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert len(data["jobs"]) == 1
    assert data["jobs"][0]["title"] == "AI Engineer"
    assert data["jobs"][0]["company"] == "Company A"
