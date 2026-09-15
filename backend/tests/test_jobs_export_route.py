from io import BytesIO
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import event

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


def test_export_silently_skips_another_users_private_imported_job(app_client):
    """A job privately imported by another user must never appear in --
    or be matched against for -- someone else's export, even when its id
    is explicitly requested. It should be dropped exactly like a
    nonexistent id (see test_export_silently_skips_nonexistent_job_ids),
    not cause a 404/500 for the whole request."""
    client, user, db_session = app_client
    other_user = User(
        id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="O", role=UserRole.USER
    )
    db_session.add(other_user)
    db_session.commit()

    private_job = _job(
        source="adzuna", external_id="private-1", title="Other User's Private Job",
        imported_by_user_id=other_user.id,
    )
    own_job = _job(source="adzuna", external_id="own-1", title="My Own Job")
    db_session.add_all([private_job, own_job])
    db_session.commit()

    resp = client.post(
        "/api/jobs/export", json={"job_ids": [private_job.id, own_job.id]}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    ws = wb["Matched Jobs"]
    assert ws.max_row == 2  # header + only the visible job
    titles = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
    assert "My Own Job" in titles
    assert "Other User's Private Job" not in titles


def test_export_400s_when_only_requested_job_is_another_users_private_import(app_client):
    client, user, db_session = app_client
    other_user = User(
        id=str(uuid.uuid4()), email="other2@example.com", password_hash="x", full_name="O2", role=UserRole.USER
    )
    db_session.add(other_user)
    db_session.commit()

    private_job = _job(source="adzuna", external_id="private-2", imported_by_user_id=other_user.id)
    db_session.add(private_job)
    db_session.commit()

    resp = client.post("/api/jobs/export", json={"job_ids": [private_job.id]}, headers=CSRF_HEADERS)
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


def _export_query_count(app_client, run_id, n_ids, include_missing_id=False):
    client, user, db_session = app_client
    jobs = [_job(source="adzuna", external_id=f"{run_id}-{i}") for i in range(n_ids)]
    db_session.add_all(jobs)
    db_session.commit()
    job_ids = [j.id for j in jobs]
    if include_missing_id:
        job_ids.append(str(uuid.uuid4()))

    queries = []

    def _before_cursor_execute(*args, **kwargs):
        queries.append(1)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        resp = client.post("/api/jobs/export", json={"job_ids": job_ids}, headers=CSRF_HEADERS)
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)

    assert resp.status_code == 200
    wb = load_workbook(BytesIO(resp.content))
    assert wb["Matched Jobs"].max_row == 1 + n_ids  # header + one row per real job, missing id skipped
    return len(queries)


def test_export_query_count_does_not_scale_with_job_id_count(app_client):
    # Before batching this was one db.get + one resolve_canonical (up to
    # one more db.get) per requested id -- up to 2 extra queries per id.
    # Batched, the id-resolution cost is two fixed queries (one IN-clause
    # fetch, one IN-clause resolve) regardless of how many ids are
    # requested, so going from 2 to 10 ids (8 extra, one of which is a
    # nonexistent id skipped either way) must add 0 queries to that part
    # -- the only per-id cost left is build_export_workbook writing one
    # extra spreadsheet row, which isn't a DB query.
    small = _export_query_count(app_client, "small", n_ids=2, include_missing_id=True)
    large = _export_query_count(app_client, "large", n_ids=10, include_missing_id=True)
    assert small == large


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
