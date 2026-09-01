import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User, UserRole


@pytest.fixture()
def client(db_session):
    user = User(
        id=str(uuid.uuid4()), email="analysis-field@example.com", password_hash="x",
        full_name="Field Tester", role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user, db_session


def test_detail_response_includes_null_analysis_before_analyzing(client):
    test_client, user, db_session = client
    jd = JobDescription(user_id=user.id, title="Test JD", source="pasted", raw_text="some text")
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get(f"/api/job-descriptions/{jd.id}")
    body = resp.json()["data"]
    assert body["analysis"] is None
    assert body["analyzed_at"] is None


def test_detail_response_includes_analysis_once_set(client):
    test_client, user, db_session = client
    from app.core.timeutil import utcnow

    jd = JobDescription(
        user_id=user.id, title="Test JD", source="pasted", raw_text="some text",
        analysis={"required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
                  "qualifications": [], "experience_requirements": [], "education_requirements": [],
                  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []},
        analyzed_at=utcnow(),
    )
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get(f"/api/job-descriptions/{jd.id}")
    body = resp.json()["data"]
    assert body["analysis"]["required_skills"] == ["Python"]
    assert body["analyzed_at"] is not None


def test_list_response_still_omits_analysis(client):
    test_client, user, db_session = client
    jd = JobDescription(user_id=user.id, title="Test JD", source="pasted", raw_text="some text")
    db_session.add(jd)
    db_session.commit()

    resp = test_client.get("/api/job-descriptions")
    body = resp.json()["data"][0]
    assert "analysis" not in body
    assert "analyzed_at" not in body
