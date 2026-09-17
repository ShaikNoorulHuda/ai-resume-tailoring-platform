import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.resume_versions import router as versions_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


@pytest.fixture()
def app_client(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="pdf@example.com", password_hash="x", full_name="PDF", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="pdfo@example.com", password_hash="x", full_name="PDFO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Backend Role", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    pdf_path = storage.save(b"%PDF-1.4 fake pdf bytes", "pdf")
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=3,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path=pdf_path,
    )
    db_session.add(version)
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, version


def test_download_pdf_returns_bytes_with_correct_headers(app_client):
    client, user, other, version = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 200
    assert resp.content == b"%PDF-1.4 fake pdf bytes"
    assert resp.headers["content-type"] == "application/pdf"
    assert 'attachment; filename="Backend Role_v3.pdf"' in resp.headers["content-disposition"]


def test_download_pdf_handles_non_ascii_job_title_without_crashing(db_session, tmp_path):
    """HTTP header values must be latin-1 encodable -- a job title with an
    em dash (or any other non-latin-1 character) previously crashed this
    route with a raw UnicodeEncodeError/500 the moment Response() tried to
    build the Content-Disposition header from it verbatim."""
    user = User(id=str(uuid.uuid4()), email="unicode@example.com", password_hash="x", full_name="U", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Live Test — Senior ML Engineer", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    pdf_path = storage.save(b"%PDF-1.4 fake pdf bytes", "pdf")
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path=pdf_path,
    )
    db_session.add(version)
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 200
    assert resp.content == b"%PDF-1.4 fake pdf bytes"
    disposition = resp.headers["content-disposition"]
    assert 'filename="Live Test  Senior ML Engineer_v1.pdf"' in disposition
    assert "filename*=UTF-8''Live%20Test%20%E2%80%94%20Senior%20ML%20Engineer_v1.pdf" in disposition


def test_download_pdf_404s_for_non_owner(app_client):
    client, user, other, version = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 404


def test_download_pdf_404s_when_file_missing_from_storage(app_client):
    client, user, other, version = app_client
    # Point the row at a path that was never written, simulating storage
    # drift, without touching the filesystem directly — `_get_owned_version`'s
    # fresh query inside the route sees this session's pending state.
    version.pdf_storage_path = "does-not-exist.pdf"
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert resp.status_code == 404
