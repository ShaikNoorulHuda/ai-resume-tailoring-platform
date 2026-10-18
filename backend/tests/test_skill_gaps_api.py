import copy
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select

from app.api.skill_gaps import router as skill_gaps_router
from app.core.rate_limit import limiter
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.user import User, UserRole

BANDS = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]
HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them."
PROFILE = {
    "summary": "Data engineer who builds batch pipelines.",
    "experience": [{"title": "Data Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
                    "description": "Built ETL pipelines in Python and Airflow for reporting."}],
    "education": [], "projects": [],
    "skills": {"programming": ["Python"], "data": ["Airflow"], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "achievements": [], "soft_skills": [], "languages": [], "skill_evidence": {},
}


def _analysis(required):
    return {"required_skills": list(required), "preferred_skills": [], "technologies": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "certifications": [], "keywords": [], "soft_skills": []}


def _user(db, email):
    user = User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="U", role=UserRole.USER)
    db.add(user)
    db.commit()
    return user


def _resume(db, user, profile=PROFILE):
    resume = Resume(user_id=user.id, original_filename="cv.pdf", storage_path="x/cv.pdf", file_type="pdf",
                    file_size_bytes=1, structured_profile=copy.deepcopy(profile) if profile is not None else None)
    db.add(resume)
    db.commit()
    return resume


def _job(db, title, analysis=None):
    job = Job(source="adzuna", external_id=str(uuid.uuid4()), title=title, company="Acme", location="London",
              description="x", requirements=[], skills=[], url=f"https://example.com/{uuid.uuid4()}",
              analysis=analysis)
    db.add(job)
    db.commit()
    return job


def _state(db, user, job, state="saved", application_status=None):
    row = JobState(user_id=user.id, job_id=job.id, state=state, application_status=application_status)
    db.add(row)
    db.commit()
    return row


def _jd(db, user, title, analysis=None, job=None):
    jd = JobDescription(user_id=user.id, title=title, source="pasted", raw_text="x", analysis=analysis,
                        job_id=job.id if job else None)
    db.add(jd)
    db.commit()
    return jd


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(skill_gaps_router, prefix="/api/skill-gaps")
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def _login(client, user):
    client.cookies.set("access_token", create_access_token(user.id))


def test_requires_auth(client):
    assert client.get("/api/skill-gaps").status_code == 401


def test_409_without_a_resume(client, db_session):
    user = _user(db_session, "a@example.com")
    _login(client, user)
    resp = client.get("/api/skill-gaps")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Upload or build your resume first"


def test_409_when_the_resume_has_no_structured_profile(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user, profile=None)
    _login(client, user)
    assert client.get("/api/skill-gaps").status_code == 409


def test_no_jobs_in_scope_returns_empty_lists_and_a_hint(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    _login(client, user)
    body = client.get("/api/skill-gaps").json()["data"]
    assert body == {
        "jobs_considered": 0, "jobs_unanalysed": [], "capped": False, "cap": 200,
        "current_bands": {band: 0 for band in BANDS}, "skills": [], "path": [], "hint": HINT,
    }
    assert list(body["current_bands"]) == BANDS


def test_only_unanalysed_jobs_in_scope_lists_them_with_no_hint(client, db_session):
    # The page tells "analyse these first" from jobs_considered == 0 with a
    # non-empty jobs_unanalysed; the save-jobs hint is only for an empty scope.
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    bare = _job(db_session, "Not analysed")
    _state(db_session, user, bare)
    raw = _jd(db_session, user, "Raw paste")
    _login(client, user)
    body = client.get("/api/skill-gaps").json()["data"]
    assert body["jobs_considered"] == 0 and body["hint"] is None
    assert body["skills"] == [] and body["path"] == []
    assert sorted(u["id"] for u in body["jobs_unanalysed"]) == sorted([bare.id, raw.id])


def test_scope_counts_saved_applied_and_pasted_once_and_lists_unanalysed(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    saved = _job(db_session, "Saved", _analysis(["Python", "Kubernetes"]))
    _state(db_session, user, saved)
    applied = _job(db_session, "Applied", _analysis(["Python", "Kubernetes", "Terraform"]))
    _state(db_session, user, applied, state=None, application_status="applied")
    hidden = _job(db_session, "Hidden", _analysis(["Kubernetes"]))
    _state(db_session, user, hidden, state="hidden")
    bare = _job(db_session, "Not analysed")
    _state(db_session, user, bare)
    _jd(db_session, user, "Linked copy", _analysis(["Kubernetes"]), job=saved)
    pasted = _jd(db_session, user, "Pasted", _analysis(["Python", "K8s"]))
    raw = _jd(db_session, user, "Raw paste")
    _login(client, user)

    resp = client.get("/api/skill-gaps")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["jobs_considered"] == 3  # saved + applied + pasted; hidden excluded, linked copy not double-counted
    assert body["capped"] is False and body["cap"] == 200 and body["hint"] is None
    assert sorted((u["kind"], u["title"], u["analyse_url"]) for u in body["jobs_unanalysed"]) == [
        ("jd", "Raw paste", f"/job-descriptions/{raw.id}"),
        ("job", "Not analysed", f"/jobs/{bare.id}"),
    ]
    assert list(body["current_bands"]) == BANDS
    assert sum(body["current_bands"].values()) == 3

    kube = next(s for s in body["skills"] if s["key"] == "kubernetes")
    assert set(kube) == {"key", "skill", "jobs_asking", "jobs_to_strong", "jobs_to_apply_first", "avg_gain",
                         "band_moves", "ad_wording"}
    assert kube["jobs_asking"] == 3
    assert {m["job_id"] for m in kube["band_moves"]} == {saved.id, applied.id, pasted.id}
    assert hidden.id not in {m["job_id"] for s in body["skills"] for m in s["band_moves"]}
    move = next(m for m in kube["band_moves"] if m["job_id"] == saved.id)
    assert set(move) == {"job_id", "title", "company", "url", "from", "to", "before", "after"}
    assert move["url"] == f"/jobs/{saved.id}" and move["company"] == "Acme"
    assert move["from"] in BANDS and move["to"] in BANDS and move["after"] >= move["before"]
    pasted_move = next(m for m in kube["band_moves"] if m["job_id"] == pasted.id)
    assert pasted_move["url"] == f"/job-descriptions/{pasted.id}" and pasted_move["company"] is None
    for stop in body["path"]:
        assert set(stop) == {"skill", "new_strong", "cumulative_strong"}


def test_a_linked_job_description_supplies_the_analysis_of_an_unanalysed_saved_job(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    job = _job(db_session, "Saved, analysed via its JD")
    _state(db_session, user, job)
    _jd(db_session, user, "Its JD", _analysis(["Python", "Kubernetes"]), job=job)
    _login(client, user)

    body = client.get("/api/skill-gaps").json()["data"]
    assert body["jobs_considered"] == 1 and body["jobs_unanalysed"] == []
    kube = next(s for s in body["skills"] if s["key"] == "kubernetes")
    assert [(m["job_id"], m["url"]) for m in kube["band_moves"]] == [(job.id, f"/jobs/{job.id}")]


def test_user_b_never_sees_user_a_jobs(client, db_session):
    a = _user(db_session, "a@example.com")
    _resume(db_session, a)
    b = _user(db_session, "b@example.com")
    _resume(db_session, b)
    a_job = _job(db_session, "A's job", _analysis(["Kubernetes"]))
    _state(db_session, a, a_job)
    _jd(db_session, a, "A's paste", _analysis(["Terraform"]))
    _jd(db_session, a, "A's raw paste")
    _login(client, b)

    body = client.get("/api/skill-gaps").json()["data"]
    assert body["jobs_considered"] == 0
    assert body["jobs_unanalysed"] == [] and body["skills"] == [] and body["path"] == []
    assert body["hint"] == HINT


def test_the_resume_and_profile_rows_are_unchanged_after_the_call(client, db_session):
    user = _user(db_session, "a@example.com")
    resume = _resume(db_session, user)
    job = _job(db_session, "Saved", _analysis(["Python", "Kubernetes"]))
    _state(db_session, user, job)
    before_profile = copy.deepcopy(resume.structured_profile)
    before_updated = resume.updated_at
    _login(client, user)

    assert client.get("/api/skill-gaps").status_code == 200
    assert resume.structured_profile == before_profile  # not mutated in memory
    db_session.expire_all()
    stored = db_session.get(Resume, resume.id)
    assert stored.structured_profile == before_profile  # nor in the database
    assert "_planner" not in stored.structured_profile["skills"]
    assert stored.updated_at == before_updated
    assert db_session.scalars(select(UserProfile)).all() == []


def test_the_rate_limiter_applies(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    _login(client, user)
    for _ in range(10):
        assert client.get("/api/skill-gaps").status_code == 200
    assert client.get("/api/skill-gaps").status_code == 429


def test_router_is_registered_in_the_app():
    from app.main import app

    assert "/api/skill-gaps" in {route.path for route in app.routes}
