import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.jobs import router as jobs_router
from app.core.job_provider import JobProvider, JobProviderError, get_job_provider
from app.core.provider_settings import ProviderDisabledError
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.user import User, UserRole
from app.models.usage_event import UsageEvent
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def _normalized(external_id="1", title="Engineer"):
    return NormalizedJob(
        external_id=external_id, source="adzuna", title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
    )


class FakeJobProvider(JobProvider):
    def __init__(self):
        self.result = JobSearchResult(jobs=[_normalized()], total_results=1, page=1)
        self.error: Exception | None = None
        self.received_params: JobSearchParams | None = None

    async def search(self, params: JobSearchParams) -> JobSearchResult:
        self.received_params = params
        if self.error:
            raise self.error
        return self.result


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="jobs@example.com", password_hash="x", full_name="Jobs", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    fake_provider = FakeJobProvider()

    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_job_provider] = lambda: fake_provider
    from app.main import http_exception_handler, provider_disabled_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(ProviderDisabledError, provider_disabled_handler)
    client = TestClient(app)
    return client, user, fake_provider, db_session


def test_search_503s_when_job_provider_disabled(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))

    # search_jobs takes `provider` via an eager Depends(get_job_provider) --
    # overriding it to raise is the same substitution this fixture already
    # does for the happy path, just returning an exception instead.
    def _raise_disabled():
        raise ProviderDisabledError("Job search is currently disabled by an administrator")

    client.app.dependency_overrides[get_job_provider] = _raise_disabled

    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})
    assert resp.status_code == 503
    assert "disabled" in resp.json()["error"]["message"].lower()


def test_search_persists_and_returns_jobs(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["total_results"] == 1
    assert body["page"] == 1
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["title"] == "Engineer"
    assert body["jobs"][0]["id"]
    assert db_session.query(Job).count() == 1
    assert fake_provider.received_params.keywords == "data scientist"


def test_search_rejects_unsupported_country_without_calling_provider(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"country": "xx"})
    assert resp.status_code == 400
    assert fake_provider.received_params is None
    assert db_session.query(Job).count() == 0


def test_search_returns_502_on_provider_error(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 502


def test_search_repeated_query_upserts_not_duplicates(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search")
    client.get("/api/jobs/search")
    assert db_session.query(Job).count() == 1


def test_search_requires_authentication(app_client):
    client, user, fake_provider, db_session = app_client
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 401


def test_search_maps_repeated_job_type_query_param(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params=[("job_type", "full_time"), ("job_type", "contract")])
    assert fake_provider.received_params.job_type == ["full_time", "contract"]


def test_search_rejects_results_per_page_over_50(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"results_per_page": 100})
    assert resp.status_code == 422


def test_search_rejects_keywords_over_200_chars(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "x" * 201})
    assert resp.status_code == 422


def test_search_rejects_location_over_200_chars(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"location": "x" * 201})
    assert resp.status_code == 422


def test_search_collapses_duplicate_across_sources_to_one_result_with_source_count(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))

    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1", title="Engineer")], total_results=1, page=1
    )
    resp1 = client.get("/api/jobs/search")
    assert len(resp1.json()["data"]["jobs"]) == 1

    fake_provider.result = JobSearchResult(
        jobs=[
            NormalizedJob(
                external_id="1", source="indeed", title="Engineer", company="Acme",
                location="London", description="Build things.", url="https://example.com/indeed/1",
            )
        ],
        total_results=1, page=1,
    )
    resp2 = client.get("/api/jobs/search")
    body = resp2.json()["data"]
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["source"] == "adzuna"  # first-seen stays canonical
    assert body["jobs"][0]["source_count"] == 2


def test_search_result_includes_experience_level(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1", title="Senior Engineer")], total_results=1, page=1
    )
    resp = client.get("/api/jobs/search")
    assert resp.json()["data"]["jobs"][0]["experience_level"] == "senior"


def test_search_non_duplicate_jobs_each_have_source_count_one(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    # Distinct titles so the two jobs don't collide on the (title, company,
    # location) triple that find_canonical_match dedupes on (Task 3) — the
    # brief's verbatim test data reused _normalized()'s shared defaults for
    # both jobs, which made them collapse to one canonical instead of
    # exercising the "two genuinely different jobs" case this test names.
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1"), _normalized(external_id="2", title="Data Scientist")],
        total_results=2, page=1,
    )
    resp = client.get("/api/jobs/search")
    body = resp.json()["data"]
    assert len(body["jobs"]) == 2
    assert all(j["source_count"] == 1 for j in body["jobs"])


def test_search_excludes_jobs_hidden_by_the_caller(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "hidden")

    resp2 = client.get("/api/jobs/search")
    assert resp2.json()["data"]["jobs"] == []


def test_search_hidden_job_still_visible_to_another_user(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "hidden")

    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(other.id))

    resp2 = client.get("/api/jobs/search")
    assert len(resp2.json()["data"]["jobs"]) == 1


def test_search_result_state_field_reflects_saved(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    job_id = resp.json()["data"]["jobs"][0]["id"]

    from app.core.job_state import set_state
    set_state(db_session, user.id, job_id, "saved")

    resp2 = client.get("/api/jobs/search")
    assert resp2.json()["data"]["jobs"][0]["state"] == "saved"


def test_search_result_state_field_is_none_by_default(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    assert resp.json()["data"]["jobs"][0]["state"] is None


def test_search_records_a_job_search_event_on_success(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params={"keywords": "data scientist"})

    events = db_session.query(UsageEvent).filter_by(event_type="job_search").all()
    assert len(events) == 1
    assert events[0].user_id == user.id
    assert events[0].provider == "adzuna"
    assert events[0].success is True
    assert events[0].meta["result_count"] == 1
    assert events[0].meta["query"] == "data scientist"


def test_search_records_a_failed_job_search_event_on_provider_error(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")

    assert resp.status_code == 502  # unchanged existing behavior
    events = db_session.query(UsageEvent).filter_by(event_type="job_search").all()
    assert len(events) == 1
    assert events[0].success is False
    assert "401" in events[0].meta["error"]


def test_search_still_succeeds_even_if_record_event_raises(app_client, monkeypatch):
    """Proves the fail-safe try/except actually works, not just that it's
    present in the code."""
    import app.api.jobs as jobs_module

    def _boom(*args, **kwargs):
        raise RuntimeError("tracking is broken")

    monkeypatch.setattr(jobs_module, "record_event", _boom)

    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})

    assert resp.status_code == 200
    assert db_session.query(UsageEvent).count() == 0  # the broken call recorded nothing, but didn't break the route either


def test_search_calls_rollback_when_commit_fails_during_tracking(app_client, monkeypatch):
    """Proves the except block actually calls db.rollback() when
    db.commit() fails for the tracking event, not just that some
    exception got swallowed somehow.

    Monkeypatching commit to raise directly (rather than corrupting real
    SQLAlchemy state) never puts the session into a genuine invalid state,
    so a test that only asserts the route still returns 200 would pass
    whether or not db.rollback() is called. This test instead spies on
    db.rollback() itself and asserts it was actually invoked.
    """
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))

    rollback_calls = []
    real_rollback = db_session.rollback

    def _tracking_rollback():
        rollback_calls.append(True)
        return real_rollback()

    monkeypatch.setattr(db_session, "rollback", _tracking_rollback)

    real_commit = db_session.commit
    commit_call_count = [0]

    def _commit_fails_on_tracking():
        commit_call_count[0] += 1
        # Commit #1 is upsert_jobs's own commit (must succeed so the route
        # proceeds past it); commit #2 is the tracking record_event commit
        # this test targets. Verified against the current search_jobs call
        # order in app/api/jobs.py.
        if commit_call_count[0] == 2:
            raise RuntimeError("DB constraint violation during tracking insert")
        return real_commit()

    monkeypatch.setattr(db_session, "commit", _commit_fails_on_tracking)

    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})

    assert resp.status_code == 200
    assert len(rollback_calls) == 1  # the except block actually called db.rollback()


def test_successful_search_records_location_in_meta(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search?keywords=engineer&location=london")
    assert resp.status_code == 200
    event = db_session.query(UsageEvent).filter_by(event_type="job_search", success=True).one()
    assert event.meta["location"] == "london"


def test_failed_search_records_location_in_meta(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search?keywords=engineer&location=berlin")
    assert resp.status_code == 502
    event = db_session.query(UsageEvent).filter_by(event_type="job_search", success=False).one()
    assert event.meta["location"] == "berlin"
