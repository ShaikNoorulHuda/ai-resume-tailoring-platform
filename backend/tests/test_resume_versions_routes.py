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
    user = User(id=str(uuid.uuid4()), email="rv@example.com", password_hash="x", full_name="RV", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="rvo@example.com", password_hash="x", full_name="RVO", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    jd_a = JobDescription(user_id=user.id, title="Role A", source="pasted", raw_text="a")
    jd_b = JobDescription(user_id=user.id, title="Role B", source="pasted", raw_text="b")
    db_session.add_all([jd_a, jd_b])
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    path_a = storage.save(b"pdf-a-bytes", "pdf")
    path_b = storage.save(b"pdf-b-bytes", "pdf")

    v_a = ResumeVersion(user_id=user.id, job_description_id=jd_a.id, version_number=1, structured_profile={"summary": "a"}, ats_score={"score": 70, "issues": []}, match_result={"overall_score": 60, "categories": {}, "requirements": []}, pdf_storage_path=path_a)
    v_b = ResumeVersion(user_id=user.id, job_description_id=jd_b.id, version_number=1, structured_profile={"summary": "b"}, ats_score={"score": 90, "issues": []}, match_result={"overall_score": 85, "categories": {}, "requirements": []}, pdf_storage_path=path_b)
    db_session.add_all([v_a, v_b])
    db_session.commit()

    app = FastAPI()
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, v_a, v_b, storage


def test_list_all_versions_includes_job_title_for_each(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/resume-versions")
    assert resp.status_code == 200
    titles = {v["job_title"] for v in resp.json()["data"]}
    assert titles == {"Role A", "Role B"}


def test_list_all_versions_only_returns_own(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get("/api/resume-versions")
    assert resp.json()["data"] == []


def test_get_version_detail_includes_full_profile(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"] == {"summary": "a"}
    assert body["match_result"]["overall_score"] == 60


def test_get_version_detail_404s_for_non_owner(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 404


def test_compare_two_versions_returns_both(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_b.id}")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["a"]["job_title"] == "Role A"
    assert body["b"]["job_title"] == "Role B"


def test_compare_404s_if_either_version_not_owned(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_b.id}")
    assert resp.status_code == 404


def test_compare_route_not_shadowed_by_detail_route(app_client):
    # Regression guard for the /compare vs /{version_id} declaration-order
    # gotcha: hitting /compare with valid a/b must reach the compare
    # handler, not 404 as if "compare" were treated as a version id.
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/resume-versions/compare?a={v_a.id}&b={v_a.id}")
    assert resp.status_code == 200
    assert "a" in resp.json()["data"] and "b" in resp.json()["data"]


def test_delete_version_removes_row_and_pdf_file(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    pdf_path = v_a.pdf_storage_path
    resp = client.delete(f"/api/resume-versions/{v_a.id}", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True
    with pytest.raises(FileNotFoundError):
        storage.read(pdf_path)


def test_delete_version_404s_for_non_owner(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.delete(f"/api/resume-versions/{v_a.id}", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 404


def test_delete_version_requires_csrf(app_client):
    client, user, other, v_a, v_b, storage = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.delete(f"/api/resume-versions/{v_a.id}")
    assert resp.status_code == 403
