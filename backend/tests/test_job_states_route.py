import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.job_states import router as job_states_router
from app.core.job_state import get_state, set_state
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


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
    app.include_router(job_states_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)

    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_put_state_saves_a_job(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["state"] == "saved"


def test_put_state_without_csrf_header_is_rejected(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"})
    assert resp.status_code == 403


def test_put_state_rejects_invalid_state_value(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/state", json={"state": "archived"}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_put_state_404s_for_unknown_job(app_client):
    client, user, db_session = app_client
    resp = client.put(f"/api/jobs/{uuid.uuid4()}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_delete_state_clears_it(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    resp = client.delete(f"/api/jobs/{job.id}/state", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["state"] is None


def test_delete_state_without_csrf_header_is_rejected(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.delete(f"/api/jobs/{job.id}/state")
    assert resp.status_code == 403


def test_get_saved_scoped_to_caller_only(app_client):
    client, user, db_session = app_client
    other_user = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(other_user)
    job = _job()
    db_session.add(job)
    db_session.commit()

    set_state(db_session, other_user.id, job.id, "saved")

    resp = client.get("/api/jobs/saved")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_get_saved_returns_the_callers_saved_jobs(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)

    resp = client.get("/api/jobs/saved")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body) == 1
    assert body[0]["id"] == job.id
    assert body[0]["state"] == "saved"


def test_get_saved_query_count_does_not_scale_with_saved_job_count(app_client):
    # Before batching, get_saved_jobs called count_sources once per saved
    # job -- one extra aggregate query per job on top of list_saved's own
    # single query. Batched, the count-sources cost is one fixed query
    # regardless of how many are saved.
    client, user, db_session = app_client

    def _save_n_jobs_and_count_queries(n):
        jobs = [_job(source="adzuna", external_id=f"s{n}-{i}") for i in range(n)]
        db_session.add_all(jobs)
        db_session.commit()
        for job in jobs:
            set_state(db_session, user.id, job.id, "saved")

        queries = []

        def _before_cursor_execute(*args, **kwargs):
            queries.append(1)

        engine = db_session.get_bind()
        event.listen(engine, "before_cursor_execute", _before_cursor_execute)
        try:
            resp = client.get("/api/jobs/saved")
        finally:
            event.remove(engine, "before_cursor_execute", _before_cursor_execute)

        assert resp.status_code == 200
        return len(queries)

    small = _save_n_jobs_and_count_queries(2)
    large = _save_n_jobs_and_count_queries(8)
    assert small == large


def test_get_job_detail_404s_for_unknown_job(app_client):
    client, user, db_session = app_client
    resp = client.get(f"/api/jobs/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_get_job_detail_resolves_duplicate_id_to_canonical(app_client):
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    resp = client.get(f"/api/jobs/{duplicate.id}")
    assert resp.status_code == 200
    assert resp.json()["data"]["id"] == canonical.id


def test_get_job_detail_includes_callers_state(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "hidden"}, headers=CSRF_HEADERS)

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.json()["data"]["state"] == "hidden"


def test_get_job_detail_state_is_none_when_never_decided(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.json()["data"]["state"] is None


def test_job_detail_route_requires_authentication(app_client):
    client, user, db_session = app_client
    client.cookies.clear()
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}")
    assert resp.status_code == 401


def test_get_job_detail_404s_on_another_users_private_imported_job(app_client):
    client, user, db_session = app_client
    other_job = _job(
        source="external:someone-else", external_id="x2", title="Secret Role",
        imported_by_user_id=str(uuid.uuid4()),
    )
    db_session.add(other_job)
    db_session.commit()

    assert client.get(f"/api/jobs/{other_job.id}").status_code == 404
    assert (
        client.put(f"/api/jobs/{other_job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS).status_code
        == 404
    )
    assert client.delete(f"/api/jobs/{other_job.id}/state", headers=CSRF_HEADERS).status_code == 404


def test_get_job_detail_succeeds_on_own_imported_job(app_client):
    client, user, db_session = app_client
    own_job = _job(
        source=f"external:{user.id}", external_id="x3", title="My Role", imported_by_user_id=user.id,
    )
    db_session.add(own_job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{own_job.id}")
    assert resp.status_code == 200


def test_put_state_on_duplicates_id_resolves_to_canonical(app_client):
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    resp = client.put(f"/api/jobs/{duplicate.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    assert get_state(db_session, user.id, canonical.id) == "saved"
    assert get_state(db_session, user.id, duplicate.id) is None


def test_delete_state_on_duplicates_id_resolves_to_canonical(app_client):
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    set_state(db_session, user.id, canonical.id, "saved")

    resp = client.delete(f"/api/jobs/{duplicate.id}/state", headers=CSRF_HEADERS)
    assert resp.status_code == 200

    assert get_state(db_session, user.id, canonical.id) is None
