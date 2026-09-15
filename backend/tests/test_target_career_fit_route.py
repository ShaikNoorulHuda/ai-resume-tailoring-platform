import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.profile import router as profile_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

ANALYSIS_JSON = """{
  "required_skills": ["Python", "Machine Learning"], "preferred_skills": [], "responsibilities": [],
  "qualifications": [], "experience_requirements": [], "education_requirements": [],
  "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": []
}"""

RESUME_PROFILE = {
    "skills": {"programming": ["Python", "Machine Learning"]},
    "experience": [], "education": [], "projects": [],
}


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = ANALYSIS_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


@pytest.fixture()
def client_and_user(db_session):
    user = User(id=str(uuid.uuid4()), email="fit@example.com", password_hash="x", full_name="Fit", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    fake_llm = FakeLLMProvider()

    app = FastAPI()
    app.include_router(profile_router, prefix="/api/profile")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    client = TestClient(app)
    return client, user, db_session, fake_llm


def test_target_career_fit_400s_with_no_target_role(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    db_session.add(UserProfile(user_id=user.id, target_roles=None))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post("/api/profile/target-career-fit", headers=CSRF)
    assert resp.status_code == 400


def test_target_career_fit_404s_with_no_resume(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    db_session.add(UserProfile(user_id=user.id, target_roles=["AI Engineer"]))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post("/api/profile/target-career-fit", headers=CSRF)
    assert resp.status_code == 404


def test_target_career_fit_200s_and_stores_score(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    db_session.add(UserProfile(user_id=user.id, target_roles=["AI Engineer"]))
    db_session.add(Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=RESUME_PROFILE, field_provenance=None,
    ))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post("/api/profile/target-career-fit", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert isinstance(body["score"], int)
    assert body["target_role"] == "AI Engineer"
    assert fake_llm.call_count == 1

    profile = db_session.query(UserProfile).filter_by(user_id=user.id).one()
    assert profile.target_career_fit_score == body["score"]
    assert profile.target_career_fit_computed_at is not None


def test_target_career_fit_502s_on_malformed_llm_response(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    fake_llm.response = "not valid json"
    db_session.add(UserProfile(user_id=user.id, target_roles=["AI Engineer"]))
    db_session.add(Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=RESUME_PROFILE, field_provenance=None,
    ))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post("/api/profile/target-career-fit", headers=CSRF)
    assert resp.status_code == 502

    profile = db_session.query(UserProfile).filter_by(user_id=user.id).one()
    assert profile.target_career_fit_score is None

    from app.models.usage_event import UsageEvent
    events = db_session.query(UsageEvent).filter_by(user_id=user.id).all()
    assert len(events) == 1
    assert events[0].success is False


def test_target_career_fit_requires_csrf(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    db_session.add(UserProfile(user_id=user.id, target_roles=["AI Engineer"]))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post("/api/profile/target-career-fit")
    assert resp.status_code == 403


def test_target_career_fit_requires_auth(client_and_user):
    client, user, db_session, fake_llm = client_and_user
    resp = client.post("/api/profile/target-career-fit", headers=CSRF)
    assert resp.status_code == 401
