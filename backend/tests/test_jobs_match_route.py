import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.jobs import router as jobs_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.provider_settings import ProviderDisabledError
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": ["3+ years experience"], "experience_requirements": [], "education_requirements": [],
  "technologies": ["Docker"], "certifications": [], "keywords": [], "soft_skills": []
}"""

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_ANALYSIS_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


def _job(**overrides):
    defaults = dict(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
        description="Build things with Python and Docker.", requirements=[], skills=[],
        url="https://example.com/1",
    )
    defaults.update(overrides)
    return Job(**defaults)


@pytest.fixture()
def app_client(db_session, monkeypatch):
    fake_llm = FakeLLMProvider()
    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    # match_job calls get_llm_provider(db) directly (not as a route-level
    # Depends()) so it can resolve the LLM lazily -- only when a job
    # actually needs analyzing, not on every request for an
    # already-analyzed job. That means app.dependency_overrides (which
    # only intercepts FastAPI-resolved Depends() parameters) can't
    # substitute it here; monkeypatching the name jobs.py itself calls is
    # the equivalent for a plain function call.
    import app.api.jobs as jobs_module

    monkeypatch.setattr(jobs_module, "get_llm_provider", lambda db: fake_llm)
    from app.main import http_exception_handler, provider_disabled_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(ProviderDisabledError, provider_disabled_handler)
    client = TestClient(app)
    return client, db_session, fake_llm


def test_match_404s_for_unknown_job(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{uuid.uuid4()}/match")
    assert resp.status_code == 404


def test_match_404s_when_no_resume(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 404
    assert "resume" in resp.json()["error"]["message"].lower()


def test_match_analyzes_caches_and_backfills_skills_and_requirements(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="c@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "location" in body["categories"]
    assert "salary" in body["categories"]
    assert fake_llm.call_count == 1

    db_session.refresh(job)
    assert job.analysis["required_skills"] == ["Python"]
    assert job.analyzed_at is not None
    assert set(job.skills) == {"Python", "Docker"}
    assert job.requirements == ["3+ years experience"]


def test_match_second_request_reuses_cached_analysis(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="d@example.com", password_hash="x", full_name="D", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    client.get(f"/api/jobs/{job.id}/match")
    assert fake_llm.call_count == 1

    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    assert fake_llm.call_count == 1  # not called again


def test_match_reuses_cached_analysis_even_when_llm_provider_disabled(app_client, monkeypatch):
    """Regression test for the lazy-resolution fix: get_llm_provider is
    called only inside the `if job.analysis is None:` branch, not as an
    eager route-level Depends(), so a request for an already-analyzed job
    must not be blocked just because an admin has since disabled the LLM
    provider — this exact request never needs it."""
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="f@example.com", password_hash="x", full_name="F", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    client.get(f"/api/jobs/{job.id}/match")
    assert fake_llm.call_count == 1  # cached now

    import app.api.jobs as jobs_module

    def _raise_disabled(db):
        raise ProviderDisabledError("AI features are currently disabled by an administrator")

    monkeypatch.setattr(jobs_module, "get_llm_provider", _raise_disabled)

    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    assert fake_llm.call_count == 1  # still not called -- cached path never touches get_llm_provider


def test_match_503s_when_llm_provider_disabled_and_analysis_not_cached(app_client, monkeypatch):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="g@example.com", password_hash="x", full_name="G", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    import app.api.jobs as jobs_module

    def _raise_disabled(db):
        raise ProviderDisabledError("AI features are currently disabled by an administrator")

    monkeypatch.setattr(jobs_module, "get_llm_provider", _raise_disabled)

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 503
    assert "disabled" in resp.json()["error"]["message"].lower()


def test_match_returns_502_on_analysis_failure(app_client):
    client, db_session, fake_llm = app_client
    fake_llm.response = "not valid json"
    user = User(id=str(uuid.uuid4()), email="e@example.com", password_hash="x", full_name="E", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 502

    db_session.refresh(job)
    assert job.analysis is None  # nothing cached on failure


def test_match_works_when_user_has_no_profile(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="f@example.com", password_hash="x", full_name="F", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()
    assert user.profile is None

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["categories"]["location"] == 100
    assert body["categories"]["salary"] == 100


def test_match_uses_stored_profile_preferences(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="g@example.com", password_hash="x", full_name="G", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    profile = UserProfile(user_id=user.id, preferred_cities=["Manchester"])
    db_session.add(profile)
    job = _job(location="Manchester City Centre")
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200
    assert resp.json()["data"]["categories"]["location"] == 100


def test_match_404s_on_another_users_private_imported_job(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="i@example.com", password_hash="x", full_name="I", role=UserRole.USER)
    db_session.add(user)
    other_job = _job(
        source="external:someone-else", external_id="x1", title="Secret Role",
        imported_by_user_id=str(uuid.uuid4()),
    )
    db_session.add(other_job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{other_job.id}/match")
    assert resp.status_code == 404


def test_match_requires_authentication(app_client):
    client, db_session, fake_llm = app_client
    job = _job()
    db_session.add(job)
    db_session.commit()

    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 401


def test_match_on_duplicates_id_resolves_and_reuses_canonical_analysis(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="h@example.com", password_hash="x", full_name="H", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()
    duplicate = _job(source="indeed", external_id="1")
    duplicate.duplicate_of_job_id = canonical.id
    db_session.add(duplicate)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{duplicate.id}/match")
    assert resp.status_code == 200
    assert fake_llm.call_count == 1

    db_session.refresh(canonical)
    assert canonical.analysis is not None
    db_session.refresh(duplicate)
    assert duplicate.analysis is None  # cached on the canonical, not the duplicate hit directly

    resp2 = client.get(f"/api/jobs/{canonical.id}/match")
    assert resp2.status_code == 200
    assert fake_llm.call_count == 1  # reused, not re-analyzed


def test_match_records_an_llm_request_event_when_analyzing(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="usage-a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].provider == "anthropic"
    assert events[0].success is True
    assert "latency_ms" in events[0].meta


def test_match_records_no_llm_request_event_when_analysis_already_cached(app_client):
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="usage-b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    client.get(f"/api/jobs/{job.id}/match")  # first call analyzes + records 1 event
    resp = client.get(f"/api/jobs/{job.id}/match")  # second call reuses cached analysis
    assert resp.status_code == 200
    assert fake_llm.call_count == 1

    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 1  # not 2


def test_match_records_a_failed_llm_request_event_on_analysis_error(app_client):
    client, db_session, fake_llm = app_client
    fake_llm.response = "not valid json"
    user = User(id=str(uuid.uuid4()), email="usage-c@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")
    assert resp.status_code == 502

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].success is False
    assert events[0].meta["error"]


def test_match_analysis_survives_a_tracking_commit_failure(app_client, monkeypatch):
    """Regression test for a bug found in Phase 5 Spec 1's final review: the
    success-path record_event() call used to defer its flush to job.analysis's
    own later db.commit(), so a tracking-only commit failure rolled back the
    freshly computed analysis along with it. record_event's success path now
    commits in its own isolated try/except (mirroring search_jobs), so a
    failure there must not touch job.analysis/skills/requirements at all.
    """
    client, db_session, fake_llm = app_client
    user = User(id=str(uuid.uuid4()), email="usage-d@example.com", password_hash="x", full_name="D", role=UserRole.USER)
    db_session.add(user)
    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=EMPTY_PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    job = _job()
    db_session.add(job)
    db_session.commit()

    real_commit = db_session.commit
    commit_call_count = [0]

    def _fail_tracking_commit_only():
        commit_call_count[0] += 1
        # Commit #1 is the tracking record_event's own isolated commit
        # (this test's target); commit #2 is job.analysis's real commit,
        # which must still succeed. Verified against match_job's current
        # call order in app/api/jobs.py.
        if commit_call_count[0] == 1:
            raise RuntimeError("DB constraint violation during tracking insert")
        return real_commit()

    monkeypatch.setattr(db_session, "commit", _fail_tracking_commit_only)

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get(f"/api/jobs/{job.id}/match")

    assert resp.status_code == 200
    assert db_session.query(UsageEvent).count() == 0  # the failed tracking insert recorded nothing

    db_session.refresh(job)
    assert job.analysis["required_skills"] == ["Python"]  # survived the earlier rollback
    assert job.analyzed_at is not None
    assert set(job.skills) == {"Python", "Docker"}
