import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": [], "experience_requirements": [], "education_requirements": [],
  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []
}"""


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_ANALYSIS_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    jd = JobDescription(user_id=user_a.id, title="A's JD", source="pasted", raw_text="some job text")
    db_session.add(jd)
    db_session.commit()

    fake_llm = FakeLLMProvider()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user_a, user_b, jd, fake_llm, db_session


def test_analyze_calls_llm_and_stores_result(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["required_skills"] == ["Python"]
    assert fake_llm.call_count == 1

    db_session.refresh(jd)
    assert jd.analysis["required_skills"] == ["Python"]
    assert jd.analyzed_at is not None


def test_analyze_second_call_uses_cache_not_llm(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 1  # not called again


def test_analyze_with_force_reruns_llm(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze?force=true", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 2


def test_analyze_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 404


def test_analyze_404s_for_nonexistent_id(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{uuid.uuid4()}/analyze", headers=CSRF)
    assert resp.status_code == 404


def test_analyze_requires_csrf(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze")
    assert resp.status_code == 403


def test_analyze_returns_502_on_malformed_llm_response(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    fake_llm.response = "not valid json"
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 502

    db_session.refresh(jd)
    assert jd.analysis is None  # nothing stored on failure


def test_analyze_records_an_llm_request_event_on_success(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].provider == "anthropic"
    assert events[0].success is True


def test_analyze_records_a_failed_llm_request_event_on_malformed_response(client_and_users):
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users
    fake_llm.response = "not valid json"
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert resp.status_code == 502

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].success is False


def test_analyze_survives_a_tracking_commit_failure(client_and_users, monkeypatch):
    """Regression test for a bug found in Phase 5 Spec 1's final review: the
    success-path record_event() call used to defer its flush to jd.analysis's
    own later db.commit(), so a tracking-only commit failure would have
    rolled the analysis back too. record_event's success path now commits in
    its own isolated try/except, so a failure there must not touch
    jd.analysis at all, and the route must still return 200.
    """
    client, user_a, user_b, jd, fake_llm, db_session = client_and_users

    real_commit = db_session.commit
    commit_call_count = [0]

    def _fail_tracking_commit_only():
        commit_call_count[0] += 1
        # Commit #1 is the tracking record_event's own isolated commit
        # (this test's target); commit #2 is jd.analysis's real commit,
        # which must still succeed. Verified against
        # analyze_job_description_route's current call order.
        if commit_call_count[0] == 1:
            raise RuntimeError("DB constraint violation during tracking insert")
        return real_commit()

    monkeypatch.setattr(db_session, "commit", _fail_tracking_commit_only)

    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)

    assert resp.status_code == 200
    assert db_session.query(UsageEvent).count() == 0  # the failed tracking insert recorded nothing

    db_session.refresh(jd)
    assert jd.analysis["required_skills"] == ["Python"]  # survived the earlier rollback
    assert jd.analyzed_at is not None
