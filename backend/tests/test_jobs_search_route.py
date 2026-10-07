import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.jobs import router as jobs_router
from app.core.job_provider import JobProvider, JobProviderError, get_job_provider
from app.core.provider_settings import ProviderDisabledError
from app.core.security import create_access_token
from app.database import get_db
from app.models.import_batch import ImportBatch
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
    # Phase 6 Spec 3: the actual frontend-visible symptom (a JS Date parser
    # reading a no-offset timestamp as local time) closed at the route
    # response level, not just the model layer test_models.py covers.
    assert body["jobs"][0]["first_seen_at"].endswith("+00:00")
    assert body["jobs"][0]["last_seen_at"].endswith("+00:00")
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


def test_search_event_records_the_active_job_provider_not_always_adzuna(app_client, monkeypatch):
    import app.core.provider_settings as provider_settings_module

    monkeypatch.setattr(provider_settings_module.settings, "JOB_PROVIDER", "demo")
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params={"keywords": "data scientist"})

    events = db_session.query(UsageEvent).filter_by(event_type="job_search").all()
    assert [e.provider for e in events] == ["demo-jobs"]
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


def test_search_event_meta_captures_full_filters_for_search_history_replay(app_client):
    """app/api/search_history.py reconstructs a "re-run" request straight
    from this meta dict -- every filter search_jobs accepts must round-trip
    through it, not just query/location."""
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get(
        "/api/jobs/search",
        params={
            "keywords": "data scientist",
            "location": "London",
            "locations": ["Manchester"],
            "salary_min": 50000,
            "salary_max": 90000,
            "job_type": ["full_time"],
            "posted_within_days": 7,
            "remote_types": ["remote"],
            "experience_levels": ["senior"],
            "companies": ["Acme"],
            "skills": ["Python"],
            "industries": ["fintech"],
        },
    )

    event = db_session.query(UsageEvent).filter_by(event_type="job_search").one()
    meta = event.meta
    assert meta["locations"] == ["Manchester"]
    assert meta["salary_min"] == 50000
    assert meta["salary_max"] == 90000
    assert meta["job_type"] == ["full_time"]
    assert meta["posted_within_days"] == 7
    assert meta["remote_types"] == ["remote"]
    assert meta["experience_levels"] == ["senior"]
    assert meta["companies"] == ["Acme"]
    assert meta["skills"] == ["Python"]
    assert meta["industries"] == ["fintech"]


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


def test_search_rejects_unsupported_remote_type(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"remote_types": "from_the_moon"})
    assert resp.status_code == 400
    assert fake_provider.received_params is None


def test_search_rejects_unsupported_experience_level(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"experience_levels": "wizard"})
    assert resp.status_code == 400
    assert fake_provider.received_params is None


def test_search_accepts_valid_remote_type_and_experience_level(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id="1", title="Senior Engineer")], total_results=1, page=1
    )
    resp = client.get(
        "/api/jobs/search", params={"remote_types": "remote", "experience_levels": "senior"}
    )
    assert resp.status_code == 200
    assert fake_provider.received_params.remote_types == ["remote"]
    assert fake_provider.received_params.experience_levels == ["senior"]


def test_search_passes_companies_skills_industries_through(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(
        "/api/jobs/search",
        params=[
            ("location", "London"),
            ("companies", "Acme"),
            ("skills", "Python"),
            ("industries", "Fintech"),
        ],
    )
    assert resp.status_code == 200
    # A locally-filtered search fans out through app/core/job_search.py --
    # received_params is the (location, page, results_per_page)-adjusted
    # copy that module actually called the provider with, not the route's
    # original params object; every other field passes through untouched.
    params = fake_provider.received_params
    assert params.location == "London"
    assert params.companies == ["Acme"]
    assert params.skills == ["Python"]
    assert params.industries == ["Fintech"]


def test_search_accepts_an_additional_location_via_locations_param(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"locations": "Manchester"})
    assert resp.status_code == 200
    # No `location` and no provider-blind filter set -- exactly one
    # effective location, so this takes job_search.py's fast path straight
    # through to the provider with `locations` carried on the params object.
    assert fake_provider.received_params.locations == ["Manchester"]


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


def _seed_canonical_plus_duplicates(db_session, run_id, n_duplicates):
    """A canonical job plus n_duplicates rows pointing at it, all
    pre-existing with (source, external_id) matching what fake_provider
    will "return" -- upsert_jobs's _find_existing path updates these
    rows in place rather than inserting new ones, preserving
    duplicate_of_job_id, so the search response collapses all of them to
    the one canonical job. `run_id` keeps external_ids unique across
    repeated calls sharing one db_session (the unique (source,
    external_id) constraint would otherwise collide)."""
    canonical = Job(
        source="adzuna", external_id=f"canon-{run_id}", title="Engineer", company="Acme", location="London",
        description="Build things.", requirements=[], skills=[], url=f"https://example.com/canon-{run_id}",
    )
    db_session.add(canonical)
    db_session.commit()

    duplicates = [
        Job(
            source="adzuna", external_id=f"dup-{run_id}-{i}", title="Engineer", company="Acme", location="London",
            description="Build things.", requirements=[], skills=[], url=f"https://example.com/dup-{run_id}-{i}",
            duplicate_of_job_id=canonical.id,
        )
        for i in range(n_duplicates)
    ]
    db_session.add_all(duplicates)
    db_session.commit()
    return canonical


def _search_query_count(app_client, run_id, n_duplicates):
    client, user, fake_provider, db_session = app_client
    canonical = _seed_canonical_plus_duplicates(db_session, run_id, n_duplicates)
    fake_provider.result = JobSearchResult(
        jobs=[_normalized(external_id=f"canon-{run_id}", title="Engineer")]
        + [_normalized(external_id=f"dup-{run_id}-{i}", title="Engineer") for i in range(n_duplicates)],
        total_results=1 + n_duplicates,
        page=1,
    )
    client.cookies.set("access_token", create_access_token(user.id))

    queries = []

    def _before_cursor_execute(*args, **kwargs):
        queries.append(1)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        resp = client.get("/api/jobs/search", params={"keywords": "engineer"})
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)

    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body["jobs"]) == 1  # all duplicates collapsed to the one canonical
    assert body["jobs"][0]["id"] == canonical.id
    return len(queries)


def _seed_imported_job(db_session, *, owner_id, batch_suffix="1", job_suffix="1"):
    """Mirrors test_import_models.py's test_job_can_be_imported_privately
    fixture shape: a real ImportBatch row (import_batch_id is a genuine FK)
    plus one Job privately owned by `owner_id`."""
    batch = ImportBatch(
        id=str(uuid.uuid4()), user_id=owner_id, original_filename=f"jobs-{batch_suffix}.xlsx",
        column_mapping={"Company": "company"}, total_rows=1, valid_rows=1,
        duplicate_rows=0, missing_description_rows=0, invalid_rows=0, status="pending",
    )
    db_session.add(batch)
    db_session.commit()

    job = Job(
        source=f"external:{owner_id}", external_id=f"row-{job_suffix}", title="AI Engineer", company="Company A",
        location="London", description="Full JD text.", requirements=[], skills=[],
        url="https://example.com/apply", source_type="external_excel",
        imported_by_user_id=owner_id, import_batch_id=batch.id,
        import_raw={"original_title": "Ai Engineer (contract)", "original_description": "Full JD text."},
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    return batch, job


def test_search_by_import_batch_id_bypasses_the_provider(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    batch, job = _seed_imported_job(db_session, owner_id=user.id)

    resp = client.get("/api/jobs/search", params={"import_batch_id": batch.id})

    assert resp.status_code == 200
    # The provider dependency is still injected (unchanged Depends), but
    # its .search() coroutine must never actually be called on this path.
    assert fake_provider.received_params is None
    body = resp.json()["data"]
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["id"] == job.id
    assert body["jobs"][0]["source_type"] == "external_excel"
    assert body["jobs"][0]["import_batch_id"] == batch.id
    # import_raw round-trips through serialization too -- OriginalJdDialog
    # (frontend) reads it verbatim to show what was actually uploaded.
    assert body["jobs"][0]["import_raw"] == {
        "original_title": "Ai Engineer (contract)", "original_description": "Full JD text.",
    }


def test_search_result_import_raw_is_null_for_a_native_provider_job(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/jobs/search", params={"keywords": "engineer"})

    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["jobs"][0]["import_raw"] is None


def test_search_by_import_batch_id_excludes_another_users_import(app_client):
    """Privacy-critical: even knowing (or guessing) a real batch id that
    belongs to a DIFFERENT user must never leak that user's private
    import — the route scopes by import_batch_id AND
    imported_by_user_id == current_user.id together, never by batch id
    alone."""
    client, user, fake_provider, db_session = app_client

    other = User(id=str(uuid.uuid4()), email="other-importer@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()
    batch, _job = _seed_imported_job(db_session, owner_id=other.id)

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"import_batch_id": batch.id})

    assert resp.status_code == 200
    assert resp.json()["data"]["jobs"] == []
    assert fake_provider.received_params is None


def test_search_by_import_batch_id_does_not_record_a_job_search_event(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    batch, _job = _seed_imported_job(db_session, owner_id=user.id)

    client.get("/api/jobs/search", params={"import_batch_id": batch.id})

    assert db_session.query(UsageEvent).filter_by(event_type="job_search").count() == 0


def test_search_query_count_does_not_scale_with_duplicate_count(app_client):
    # Both runs collapse to exactly 1 canonical job in the response, so
    # resolve_canonical_batch/count_sources_batch's cost is identical
    # either way; the only thing that legitimately still scales with raw
    # result count is upsert_jobs's own per-raw-job cost (SELECT
    # find_existing + UPDATE last_seen_at + refresh -- 3 queries/job, out
    # of this task's scope, unchanged) -- so going from 2 to 8 duplicates
    # (6 extra raw jobs) must add exactly 18 queries. Before batching,
    # resolve_canonical also ran once per raw job, so the same jump would
    # have added 24 (18 upsert + 6 resolve_canonical), not 18.
    small = _search_query_count(app_client, "small", n_duplicates=2)
    large = _search_query_count(app_client, "large", n_duplicates=8)
    assert large - small == 18
