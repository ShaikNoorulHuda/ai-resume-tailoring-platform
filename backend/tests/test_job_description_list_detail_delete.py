import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    jd_a1 = JobDescription(user_id=user_a.id, title="A's First JD", source="pasted", raw_text="text one")
    jd_a2 = JobDescription(user_id=user_a.id, title="A's Second JD", source="pasted", raw_text="text two")
    db_session.add_all([jd_a1, jd_a2])
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user_a, user_b, jd_a1, jd_a2


def test_list_returns_only_own_jds_as_summaries(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/job-descriptions")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body) == 2
    assert "raw_text" not in body[0]  # summary only, not the full text
    titles = {item["title"] for item in body}
    assert titles == {"A's First JD", "A's Second JD"}


def test_list_returns_empty_for_user_with_none(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/job-descriptions")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_detail_returns_full_text_for_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 200
    assert resp.json()["data"]["raw_text"] == "text one"


def test_detail_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 404


def test_detail_404s_for_nonexistent_id(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get(f"/api/job-descriptions/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_delete_removes_own_jd(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}", headers=CSRF)
    assert resp.status_code == 200
    assert client.get("/api/job-descriptions").json()["data"].__len__() == 1


def test_delete_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}", headers=CSRF)
    assert resp.status_code == 404


def test_delete_requires_csrf(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 403


def test_delete_job_description_also_deletes_its_resume_version_pdfs(db_session, tmp_path):
    from app.core.storage import LocalStorage, get_storage
    from app.models.resume_version import ResumeVersion

    user = User(id=str(uuid.uuid4()), email="cascade-pdf@example.com", password_hash="x", full_name="X", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x")
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    pdf_path = storage.save(b"pdf-bytes", "pdf")
    db_session.add(ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path=pdf_path,
    ))
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.delete(f"/api/job-descriptions/{jd.id}", headers=CSRF)
    assert resp.status_code == 200

    with pytest.raises(FileNotFoundError):
        storage.read(pdf_path)
