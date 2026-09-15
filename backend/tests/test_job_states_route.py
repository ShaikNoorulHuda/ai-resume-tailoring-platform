import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.job_states import router as job_states_router
from app.core.job_state import get_or_create_state, get_state, set_state
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.job_state import JobState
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


def test_get_saved_with_filter_applied_returns_jobs_with_application_status_regardless_of_state(app_client):
    """?filter=applied is the "application_status_only" variant the Applied
    tab (JobsTabs -> /jobs/saved?filter=applied) needs -- unlike the default
    list_saved behavior, it must include a job the caller applied to but
    never saved, and it must exclude a job the caller merely saved."""
    client, user, db_session = app_client
    applied_job = _job(source="adzuna", external_id="applied")
    saved_only_job = _job(source="adzuna", external_id="saved-only")
    db_session.add_all([applied_job, saved_only_job])
    db_session.commit()

    client.put(f"/api/jobs/{applied_job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    client.put(f"/api/jobs/{saved_only_job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)

    resp = client.get("/api/jobs/saved?filter=applied")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert [row["id"] for row in body] == [applied_job.id]
    assert body[0]["application_status"] == "applied"


def test_get_saved_with_filter_applied_scoped_to_caller_only(app_client):
    client, user, db_session = app_client
    other_user = User(id=str(uuid.uuid4()), email="c@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(other_user)
    job = _job()
    db_session.add(job)
    db_session.commit()

    other_row = get_or_create_state(db_session, other_user.id, job.id)
    other_row.application_status = "applied"
    db_session.commit()

    resp = client.get("/api/jobs/saved?filter=applied")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_get_saved_without_filter_still_only_returns_saved_rows(app_client):
    """Default behavior (no `filter` param) is unchanged -- a job the caller
    applied to but never saved must NOT leak into the plain Saved tab."""
    client, user, db_session = app_client
    applied_only_job = _job(source="adzuna", external_id="applied-only")
    db_session.add(applied_only_job)
    db_session.commit()

    client.put(f"/api/jobs/{applied_only_job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)

    resp = client.get("/api/jobs/saved")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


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


def test_put_application_sets_status_and_stamps_applied_at(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["application_status"] == "applied"
    assert resp.json()["data"]["applied_at"] is not None


def test_put_application_transition_keeps_original_applied_at(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    first = client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    applied_at = first.json()["data"]["applied_at"]

    second = client.put(f"/api/jobs/{job.id}/application", json={"status": "interviewing"}, headers=CSRF_HEADERS)
    assert second.json()["data"]["application_status"] == "interviewing"
    assert second.json()["data"]["applied_at"] == applied_at


def test_put_application_rejects_unknown_status(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": "ghosted"}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_put_application_null_clears_status(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": None}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["application_status"] is None
    # applied_at is only ever set going forward, on a fresh transition into
    # "applied" -- clearing status back to null does not erase the record
    # of when the user originally applied.
    assert resp.json()["data"]["applied_at"] is not None


def test_delete_state_keeps_the_row_when_applied_at_survived_a_null_clear(app_client):
    """Sequence: apply (sets application_status + applied_at) -> clear status
    to null via PUT /application (application_status goes None, applied_at
    deliberately survives -- see test_put_application_null_clears_status) ->
    unsave via DELETE /{job_id}/state. The row must NOT be deleted: applied_at
    still holds real application-tracking data even though application_status
    is now None, so clear_state must keep the row (state nulled out) instead
    of erasing the applied_at timestamp that was just preserved."""
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    cleared = client.put(f"/api/jobs/{job.id}/application", json={"status": None}, headers=CSRF_HEADERS)
    assert cleared.json()["data"]["application_status"] is None
    assert cleared.json()["data"]["applied_at"] is not None

    resp = client.delete(f"/api/jobs/{job.id}/state", headers=CSRF_HEADERS)
    assert resp.status_code == 200

    row = db_session.query(JobState).filter_by(user_id=user.id, job_id=job.id).one()
    assert row.state is None
    assert row.application_status is None
    assert row.applied_at is not None


def test_put_application_404s_for_unknown_job(app_client):
    client, user, db_session = app_client
    resp = client.put(f"/api/jobs/{uuid.uuid4()}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_put_application_without_csrf_header_is_rejected(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"})
    assert resp.status_code == 403


def test_put_application_requires_authentication(app_client):
    client, user, db_session = app_client
    client.cookies.clear()
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 401


def test_put_application_404s_on_another_users_private_imported_job(app_client):
    client, user, db_session = app_client
    other_job = _job(
        source="external:someone-else", external_id="x4", title="Secret Role",
        imported_by_user_id=str(uuid.uuid4()),
    )
    db_session.add(other_job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{other_job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_put_application_on_duplicates_id_resolves_to_canonical(app_client):
    client, user, db_session = app_client
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1", duplicate_of_job_id=canonical.id)
    db_session.add(duplicate)
    db_session.commit()

    resp = client.put(f"/api/jobs/{duplicate.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    assert get_state(db_session, user.id, canonical.id) is None  # save/hide state untouched
    row = db_session.query(JobState).filter_by(user_id=user.id, job_id=canonical.id).one()
    assert row.application_status == "applied"


def test_put_application_without_prior_save_or_hide_does_not_require_a_state(app_client):
    """A JobState row can now exist purely for application tracking -- the
    user never saved or hid this job."""
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    row = db_session.query(JobState).filter_by(user_id=user.id, job_id=job.id).one()
    assert row.state is None
    assert row.application_status == "applied"


def test_get_job_detail_includes_application_status_after_put_application(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/application", json={"status": "interviewing"}, headers=CSRF_HEADERS)

    resp = client.get(f"/api/jobs/{job.id}")
    body = resp.json()["data"]
    assert body["application_status"] == "interviewing"
    assert body["applied_at"] is None  # never transitioned through "applied"


def test_get_saved_jobs_includes_application_status(app_client):
    client, user, db_session = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.put(f"/api/jobs/{job.id}/state", json={"state": "saved"}, headers=CSRF_HEADERS)
    client.put(f"/api/jobs/{job.id}/application", json={"status": "applied"}, headers=CSRF_HEADERS)

    resp = client.get("/api/jobs/saved")
    body = resp.json()["data"]
    assert len(body) == 1
    assert body[0]["state"] == "saved"
    assert body[0]["application_status"] == "applied"
    assert body[0]["applied_at"] is not None
