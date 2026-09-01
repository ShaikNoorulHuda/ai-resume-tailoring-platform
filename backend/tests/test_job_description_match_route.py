import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.user import User, UserRole

ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [], "projects": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    return TestClient(app), db_session


def test_match_404s_when_jd_not_analyzed(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="x@example.com", password_hash="x", full_name="X", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404


def test_match_404s_when_no_resume(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="y@example.com", password_hash="x", full_name="Y", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404


def test_match_returns_computed_result(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="z@example.com", password_hash="x", full_name="Z", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=user.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["overall_score"] == 100  # only required_skills=["Python"], resume has python -> strong match
    assert body["categories"]["skills"] == 100


def test_match_404s_for_non_owner(app_client):
    client, db_session = app_client
    owner = User(id=str(uuid.uuid4()), email="owner@example.com", password_hash="x", full_name="Owner", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add_all([owner, other])
    db_session.commit()
    from app.core.timeutil import utcnow

    jd = JobDescription(user_id=owner.id, title="JD", source="pasted", raw_text="text", analysis=ANALYSIS, analyzed_at=utcnow())
    db_session.add(jd)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/match")
    assert resp.status_code == 404
