import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

PROFILE = {
    "personal_information": {"name": "Jane", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Experienced engineer.",
    "education": [{"degree": "BS CS", "institution": "State U", "start_date": "2016", "end_date": "2020"}],
    "experience": [{"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Led migration of 5 services."}],
    "projects": [], "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


@pytest.fixture()
def app_client(db_session):
    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    return TestClient(app), db_session


def test_ats_score_404s_when_no_resume(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="none@example.com", password_hash="x", full_name="None", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume/ats-score")
    assert resp.status_code == 404


def test_ats_score_returns_computed_result(app_client):
    client, db_session = app_client
    user = User(id=str(uuid.uuid4()), email="has@example.com", password_hash="x", full_name="Has", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume/ats-score")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "score" in body
    assert "issues" in body
