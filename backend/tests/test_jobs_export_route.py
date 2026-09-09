from io import BytesIO
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api.jobs import router as jobs_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.resume import Resume
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}

EMPTY_ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}


def _job(source="adzuna", external_id="1", **overrides):
    defaults = dict(
        source=source, external_id=external_id, title="Engineer", company="Acme", location="London",
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/{source}/{external_id}",
    )
    defaults.update(overrides)
    return Job(**defaults)


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)

    user = User(id=str(uuid.uuid4()), email="export@example.com", password_hash="x", full_name="E", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_export_returns_a_valid_workbook(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "attachment" in resp.headers["content-disposition"]
    wb = load_workbook(BytesIO(resp.content))
    assert wb.sheetnames == ["Matched Jobs", "Summary"]


def test_export_with_search_criteria_adds_second_sheet(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export",
        json={"job_ids": [job.id], "search_criteria": {"keywords": "Data Scientist"}},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb.sheetnames == ["Matched Jobs", "Search Criteria", "Summary"]


def test_export_fills_match_columns_when_analysis_cached_and_resume_present(app_client):
    client, user, db_session = app_client
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job(analysis=EMPTY_ANALYSIS)
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is not None  # Match Score populated


def test_export_leaves_match_columns_blank_when_analysis_not_cached(app_client):
    client, user, db_session = app_client
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()  # analysis is None
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is None


def test_export_leaves_match_columns_blank_when_no_resume(app_client):
    client, user, db_session = app_client
    job = _job(analysis=EMPTY_ANALYSIS)
    db_session.add(job)
    db_session.commit()
    assert user.resume is None

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]}, headers=CSRF_HEADERS)
    wb = load_workbook(BytesIO(resp.content))
    row = [c.value for c in wb["Matched Jobs"][2]]
    assert row[12] is None


def test_export_silently_skips_nonexistent_job_ids(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export", json={"job_ids": [job.id, str(uuid.uuid4())]}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb["Matched Jobs"].max_row == 2  # header + the one real job


def test_export_400s_when_every_id_is_nonexistent(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/export", json={"job_ids": [str(uuid.uuid4())]}, headers=CSRF_HEADERS)
    assert resp.status_code == 400


def test_export_requires_csrf_header(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id]})
    assert resp.status_code == 403


def test_export_requires_authentication(app_client):
    client, user, db_session = app_client
    client.cookies.clear()
    resp = client.post("/api/jobs/export", json={"job_ids": ["x"]}, headers=CSRF_HEADERS)
    assert resp.status_code == 401


def test_export_rejects_empty_job_ids(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/export", json={"job_ids": []}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_export_resolves_duplicate_job_id_to_canonical(app_client):
    """Mirrors search_jobs/match_job/get_job_detail's existing
    resolve_canonical behavior -- exporting a duplicate's id should export
    the canonical (fully-populated) row, not the duplicate stub."""
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1", title="Canonical Title")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", title="Duplicate Title", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [duplicate.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    ws = wb["Matched Jobs"]
    assert ws.max_row == 2  # header + the one canonical row
    assert ws.cell(row=2, column=1).value == "Canonical Title"


def test_export_dedupes_repeated_job_id_to_a_single_row(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [job.id, job.id]}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb["Matched Jobs"].max_row == 2  # header + one row, not two


def test_export_rejects_malformed_search_criteria_shape_instead_of_500ing(app_client):
    """A nested dict value (e.g. {"keywords": {"a": 1}}) previously reached
    job_export.py unvalidated and raised an unhandled ValueError there
    (openpyxl can't write a dict as a cell value) -- a 500. The tightened
    schema now rejects it at the request boundary as a 422."""
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export",
        json={"job_ids": [job.id], "search_criteria": {"keywords": {"a": 1}}},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 422


def test_export_rejects_too_many_job_ids(app_client):
    client, user, db_session = app_client
    resp = client.post(
        "/api/jobs/export", json={"job_ids": [str(uuid.uuid4()) for _ in range(201)]}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 422


def test_export_records_a_job_export_event(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.post(
        "/api/jobs/export", json={"job_ids": [job.id], "search_criteria": None}, headers=CSRF_HEADERS,
    )

    assert resp.status_code == 200
    events = db_session.query(UsageEvent).filter_by(event_type="job_export").all()
    assert len(events) == 1
    assert events[0].user_id == user.id
    assert events[0].provider is None
    assert events[0].success is True
    assert events[0].meta["job_count"] == 1
