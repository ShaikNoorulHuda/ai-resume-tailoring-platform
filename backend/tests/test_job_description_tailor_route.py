import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

VALID_TAILOR_JSON = """{
  "summary": "Backend engineer focused on Python APIs.",
  "experience": [{"index": 0, "bullets": ["Worked on Python API stuff."]}],
  "projects": [],
  "projects_order": [],
  "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []}
}"""

VALID_ANALYSIS_JSON = """{
  "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
  "qualifications": [], "experience_requirements": [], "education_requirements": [],
  "technologies": [], "certifications": [], "keywords": [], "soft_skills": []
}"""

PROFILE = {
    "personal_information": {"name": "Jane", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer.",
    "education": [{"degree": "BS CS", "institution": "State U", "start_date": "2016", "end_date": "2020"}],
    "experience": [{"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Worked on Python API stuff."}],
    "projects": [], "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


class FakeLLMProvider(LLMProvider):
    def __init__(self, tailor_response: str = VALID_TAILOR_JSON, analysis_response: str = VALID_ANALYSIS_JSON):
        self.tailor_response = tailor_response
        self.analysis_response = analysis_response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        self.call_count += 1
        # jd_analysis system prompt starts differently from tailoring's — route on that
        if "job description analyzer" in system:
            return self.analysis_response
        return self.tailor_response


@pytest.fixture()
def app_client(db_session, tmp_path, monkeypatch):
    user = User(id=str(uuid.uuid4()), email="tailor@example.com", password_hash="x", full_name="Tailor", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="other@example.com", password_hash="x", full_name="Other", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()

    resume = Resume(
        user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
        file_size_bytes=100, structured_profile=PROFILE, field_provenance=None,
    )
    db_session.add(resume)
    jd = JobDescription(user_id=user.id, title="Backend Role", source="pasted", raw_text="Python backend role.")
    db_session.add(jd)
    db_session.commit()

    fake_llm = FakeLLMProvider()
    storage = LocalStorage(str(tmp_path))

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    # tailor_job_description still takes llm via an eager Depends(), so the
    # override above covers it -- but these tests also call POST .../analyze
    # on the same router, and analyze_job_description_route now resolves
    # the LLM lazily via a direct get_llm_provider(db) call rather than a
    # route-level Depends(), which dependency_overrides can't intercept.
    # Patch the name job_descriptions.py itself calls for that endpoint too.
    import app.api.job_descriptions as jd_module

    monkeypatch.setattr(jd_module, "get_llm_provider", lambda db: fake_llm)
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, other, jd, fake_llm, storage, db_session


def test_tailor_creates_version_with_scores_and_pdf(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["version_number"] == 1
    assert body["structured_profile"]["summary"] == "Backend engineer focused on Python APIs."
    assert body["structured_profile"]["experience"][0]["company"] == "Acme"  # locked field preserved
    assert "score" in body["ats_result"]
    assert "overall_score" in body["match_result"]

    versions = db_session.query(ResumeVersion).all()
    assert len(versions) == 1
    assert storage.read(versions[0].pdf_storage_path)  # PDF bytes were actually written
    assert fake_llm.call_count == 3  # one analyze call + tailor's summary call + one bullet call (1 job, 0 projects)


def test_tailor_reuses_cached_analysis_without_reanalyzing(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)
    assert fake_llm.call_count == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 3  # cached analyze (0 more calls) + 2 tailor calls (summary + 1 job)


def test_tailor_increments_version_number_on_regenerate(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    first = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    second = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    assert first["version_number"] == 1
    assert second["version_number"] == 2
    assert first["id"] != second["id"]


def test_tailor_version_number_stays_monotonic_after_deletion(app_client):
    # Regression: version_number used to be COUNT(*) + 1, which collides
    # after a version is deleted. It must be MAX(version_number) + 1 instead.
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    first = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    second = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    assert first["version_number"] == 1
    assert second["version_number"] == 2

    v1 = db_session.get(ResumeVersion, first["id"])
    db_session.delete(v1)
    db_session.commit()
    assert db_session.query(ResumeVersion).count() == 1  # only v2 remains

    third = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF).json()["data"]
    assert third["version_number"] == 3


def test_tailor_404s_when_no_resume(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    jd2 = JobDescription(user_id=other.id, title="No Resume JD", source="pasted", raw_text="text")
    db_session.add(jd2)
    db_session.commit()
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.post(f"/api/job-descriptions/{jd2.id}/tailor", headers=CSRF)
    assert resp.status_code == 404


def test_tailor_404s_for_non_owner(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 404


def test_tailor_requires_csrf(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor")
    assert resp.status_code == 403


def test_tailor_drops_an_invented_skill_and_still_creates_a_version(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    fake_llm.tailor_response = VALID_TAILOR_JSON.replace('"Python"', '"Python", "Rust"')
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "Rust" not in str(body["structured_profile"]["skills"])
    assert body["tailoring_report"]["skills_dropped_as_invented"] == ["Rust"]
    assert db_session.query(ResumeVersion).count() == 1


def test_tailor_falls_back_to_source_resume_when_llm_returns_garbage(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    fake_llm.tailor_response = "this is not json"
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert "not valid JSON" in body["tailoring_report"]["llm_error"]
    assert body["structured_profile"]["experience"][0]["company"] == "Acme"
    assert db_session.query(ResumeVersion).count() == 1


def test_tailor_records_llm_request_events_for_both_analyze_and_tailor(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200

    events = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=True).all()
    assert len(events) == 2  # one for the conditional analyze, one for the tailor call
    assert all(e.provider == "anthropic" for e in events)


def test_tailor_records_only_one_llm_request_event_when_analysis_already_cached(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)  # pre-caches jd.analysis, 1 event
    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 1

    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200
    assert fake_llm.call_count == 3  # 1 (cached analyze, no LLM call) + 2 (tailor: summary + 1 job)

    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 2  # +1 for tailor only


def test_tailor_records_a_failed_llm_request_event_when_llm_output_was_unusable(app_client):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    fake_llm.tailor_response = "garbage"
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200  # deterministic fallback still produced a version

    succeeded = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=True).all()
    failed = db_session.query(UsageEvent).filter_by(event_type="llm_request", success=False).all()
    assert len(succeeded) == 1  # the conditional analyze succeeded
    assert len(failed) == 1  # the tailor call never produced JSON


def test_tailor_conditional_analysis_survives_a_tracking_commit_failure(app_client, monkeypatch):
    """Regression test for a bug found in Phase 5 Spec 1's final review: the
    conditional analyze step used to assign jd.analysis directly from
    analyze_job_description()'s result BEFORE the tracking record_event
    try/except ran, so a tracking-commit failure's db.rollback() (which
    discards every pending change in the session, not just the tracking
    row) would wipe jd.analysis out from under the request. jd.analysis is
    now assigned only after the tracking block commits, so a tracking
    failure here must not affect it, and the whole tailor request must
    still complete successfully.
    """
    client, user, other, jd, fake_llm, storage, db_session = app_client

    real_commit = db_session.commit
    commit_call_count = [0]

    def _fail_first_commit_only():
        commit_call_count[0] += 1
        # Commit #1 is the conditional-analyze tracking event's own isolated
        # commit (this test's target); commits #2+ (jd.analysis, the tailor
        # tracking event, the new ResumeVersion) must still succeed.
        if commit_call_count[0] == 1:
            raise RuntimeError("DB constraint violation during tracking insert")
        return real_commit()

    monkeypatch.setattr(db_session, "commit", _fail_first_commit_only)

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)

    assert resp.status_code == 200
    assert db_session.query(ResumeVersion).count() == 1

    db_session.refresh(jd)
    assert jd.analysis["required_skills"] == ["Python"]  # survived the earlier rollback
    assert jd.analyzed_at is not None

    # The failed tracking insert recorded nothing; only the tailor call's own
    # (unaffected) success event exists.
    events = db_session.query(UsageEvent).filter_by(event_type="llm_request").all()
    assert len(events) == 1
    assert events[0].success is True


def test_tailor_final_success_survives_a_tracking_commit_failure(app_client, monkeypatch):
    """Regression test for the same bug class as above, at the unconditional
    tailor-call success site: its record_event() now commits in its own
    isolated try/except instead of deferring to the ResumeVersion's later
    commit, so a tracking-commit failure there must not prevent the
    ResumeVersion from being created.
    """
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)  # pre-cache analysis, 1 event

    real_commit = db_session.commit
    commit_call_count = [0]

    def _fail_first_commit_only():
        commit_call_count[0] += 1
        # With analysis pre-cached, the tailor route skips the conditional
        # analyze branch entirely — commit #1 in this request is the tailor
        # call's own tracking event (this test's target); commit #2 is the
        # new ResumeVersion, which must still succeed.
        if commit_call_count[0] == 1:
            raise RuntimeError("DB constraint violation during tracking insert")
        return real_commit()

    monkeypatch.setattr(db_session, "commit", _fail_first_commit_only)

    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)

    assert resp.status_code == 200
    assert db_session.query(ResumeVersion).count() == 1

    # The pre-cache analyze's event is untouched; the tailor call's own
    # tracking insert failed and recorded nothing.
    assert db_session.query(UsageEvent).filter_by(event_type="llm_request").count() == 1


def test_tailor_removes_its_pdf_when_the_version_commit_fails(app_client, monkeypatch):
    client, user, other, jd, fake_llm, storage, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.post(f"/api/job-descriptions/{jd.id}/analyze", headers=CSRF)  # pre-cache analysis

    saved: list[str] = []
    real_save = storage.save
    real_commit = db_session.commit
    commits = [0]

    def tracking_save(content, extension):
        saved.append(real_save(content, extension))
        return saved[-1]

    def fail_version_commit():
        commits[0] += 1
        if commits[0] == 2:  # commit 1 is the tracking event, 2 the version
            raise RuntimeError("database went away")
        return real_commit()

    monkeypatch.setattr(storage, "save", tracking_save)
    monkeypatch.setattr(db_session, "commit", fail_version_commit)
    with pytest.raises(RuntimeError):
        client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert len(saved) == 1
    with pytest.raises(FileNotFoundError):
        storage.read(saved[0])


def test_tailor_fits_a_master_resume_into_two_pages(app_client):
    from io import BytesIO
    from pypdf import PdfReader

    client, user, other, jd, fake_llm, storage, db_session = app_client
    long_bullet = (
        "Designed and maintained Python backend APIs for internal analytics teams, covering request "
        "validation, error handling, automated tests and deployment documentation for each service."
    )
    master = {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
        "summary": "Backend engineer focused on Python APIs.",
        "education": [{"degree": "BSc Computer Science", "institution": "Uni", "start_date": "2014", "end_date": "2017"}],
        "experience": [
            {"title": f"Engineer {n}", "company": f"Company {n}", "start_date": str(2023 - n), "end_date": str(2024 - n),
             "description": "\n".join(f"{long_bullet} ({n}.{k})." for k in range(6))}
            for n in range(8)
        ],
        "projects": [f"Project {n}\nBuilt a Python API for project {n}.\nWrote its tests." for n in range(8)],
        "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
        "certifications": [], "languages": [], "achievements": [],
    }
    resume = db_session.query(Resume).filter_by(user_id=user.id).one()
    resume.structured_profile = master
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    selection = body["tailoring_report"]["selection"]
    assert selection["fit_failed"] is False
    assert any(o["kind"] == "project" for o in selection["omitted"])
    version = db_session.get(ResumeVersion, body["id"])
    assert len(PdfReader(BytesIO(storage.read(version.pdf_storage_path))).pages) <= 2


def test_tailor_runs_the_page_fit_off_the_event_loop(app_client, monkeypatch):
    import asyncio

    import app.api.job_descriptions as jd_module

    client, user, other, jd, fake_llm, storage, db_session = app_client
    real_fit = jd_module.fit_to_two_pages
    seen = []

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append("event loop")
        except RuntimeError:
            seen.append("worker thread")
        return real_fit(*args, **kwargs)

    monkeypatch.setattr(jd_module, "fit_to_two_pages", spy)
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert seen == ["worker thread"]


def test_tailor_fits_a_long_master_with_few_pdf_builds(app_client, monkeypatch):
    import app.pdf.original_style as original_style

    client, user, other, jd, fake_llm, storage, db_session = app_client
    long_bullet = (
        "Designed and maintained Python backend APIs for internal analytics teams, covering request "
        "validation, error handling, automated tests and deployment documentation for each service."
    )
    master = {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
        "summary": "Backend engineer focused on Python APIs.",
        "education": [{"degree": "BSc Computer Science", "institution": "Uni", "start_date": "2014", "end_date": "2017"}],
        "experience": [
            {"title": f"Engineer {n}", "company": f"Company {n}", "start_date": str(2023 - n), "end_date": str(2024 - n),
             "description": "\n".join(f"• {long_bullet[:-1]} ({n}.{k})." for k in range(8))}
            for n in range(10)
        ],
        "projects": [f"Project {n}\n• Built a Python API for project {n}.\n• Wrote its tests." for n in range(10)],
        "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
        "certifications": [], "languages": [], "achievements": [],
    }
    resume = db_session.query(Resume).filter_by(user_id=user.id).one()
    resume.structured_profile = master
    db_session.commit()

    builds = []
    real_build = original_style.OriginalStyleTemplate._build
    monkeypatch.setattr(original_style.OriginalStyleTemplate, "_build",
                        lambda self, *a, **k: builds.append(a[2]) or real_build(self, *a, **k))
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["tailoring_report"]["selection"]["fit_failed"] is False
    assert body["page_count"] <= 2
    assert min(builds) >= 10.5
    assert len(builds) <= 12, builds
