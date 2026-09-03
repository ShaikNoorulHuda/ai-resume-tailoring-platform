import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="v@example.com", password_hash="x", full_name="V", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="vo@example.com", password_hash="x", full_name="VO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Role", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()
    db_session.add_all([
        ResumeVersion(user_id=user.id, job_description_id=jd.id, version_number=1, structured_profile={}, ats_score={"score": 70}, match_result={"overall_score": 60}, pdf_storage_path="a.pdf"),
        ResumeVersion(user_id=user.id, job_description_id=jd.id, version_number=2, structured_profile={}, ats_score={"score": 80}, match_result={"overall_score": 75}, pdf_storage_path="b.pdf"),
    ])
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, jd


def test_list_versions_returns_newest_first(app_client):
    client, user, other, jd = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/versions")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert [v["version_number"] for v in body] == [2, 1]
    assert body[0]["job_title"] == "Role"


def test_list_versions_404s_for_non_owner(app_client):
    client, user, other, jd = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/job-descriptions/{jd.id}/versions")
    assert resp.status_code == 404
