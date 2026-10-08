import uuid
from io import BytesIO

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.api.resume_versions import router as versions_router
from app.core.rate_limit import limiter
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
    "summary": "ML engineer using Python and PyTorch.",
    "key_skills": ["Python", "PyTorch"],
    "education": [],
    "experience": [{"title": "ML Engineer", "company": "Acme", "start_date": "2022", "end_date": "Present",
                    "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot."],
    "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": ["PyTorch"], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [], "soft_skills": [], "skill_evidence": {},
}
ANALYSIS = {"required_skills": ["Python", "Kubernetes"], "technologies": ["Kubernetes"], "preferred_skills": []}


@pytest.fixture()
def setup(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="ed@example.com", password_hash="x", full_name="Ed", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="edo@example.com", password_hash="x", full_name="Edo", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    db_session.add(Resume(user_id=user.id, original_filename="cv.pdf", file_type="pdf", file_size_bytes=1,
                          storage_path="cv.pdf", structured_profile=PROFILE, field_provenance=None))
    jd = JobDescription(user_id=user.id, title="ML Role", source="pasted", raw_text="a", analysis=ANALYSIS)
    db_session.add(jd)
    db_session.commit()
    storage = LocalStorage(str(tmp_path))
    old_path = storage.save(b"old-pdf", "pdf")
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1, structured_profile=PROFILE,
        ats_score={"score": 50, "issues": []}, match_result={"overall_score": 40},
        tailoring_report={"evidenced_terms": ["Python"], "selection": {"kept": [], "omitted": [], "fit_failed": False}},
        pdf_storage_path=old_path, page_count=1,
    )
    db_session.add(version)
    db_session.commit()

    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, other, version, storage, old_path, db_session


def _edited(**changes) -> dict:
    return {**PROFILE, **changes}


def test_put_saves_profile_rerenders_and_rescores(setup):
    client, user, other, version, storage, old_path, db = setup
    edited = _edited(summary="ML engineer shipping Python and PyTorch models to production.")
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == edited["summary"]
    assert body["is_edited"] is True
    assert body["page_count"] == 1
    assert body["edited_at"] is not None
    assert "keyword_match" in body["match_result"]
    db.refresh(version)
    assert version.generated_profile == PROFILE
    new_pdf = storage.read(version.pdf_storage_path)
    assert "production" in PdfReader(BytesIO(new_pdf)).pages[0].extract_text()
    with pytest.raises(FileNotFoundError):
        storage.read(old_path)


def test_second_edit_keeps_the_first_generated_profile(setup):
    client, user, other, version, storage, old_path, db = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="First edit.")}, headers=CSRF)
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Second edit.")}, headers=CSRF)
    db.refresh(version)
    assert version.generated_profile["summary"] == PROFILE["summary"]


def test_put_returns_warnings_for_unbacked_terms(setup):
    client, user, other, version, *_ = setup
    edited = _edited(experience=[{**PROFILE["experience"][0], "description": "Trained PyTorch models on Kubernetes."}])
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    assert {"where": "experience[0].bullets[0]", "term": "Kubernetes", "kind": "term"} in resp.json()["data"]["warnings"]


def test_put_rejects_bad_schema(setup):
    client, user, other, version, *_ = setup
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": {"experience": [{"company": "x"}]}}, headers=CSRF)
    assert resp.status_code == 422


def test_put_requires_csrf_header(setup):
    client, user, other, version, *_ = setup
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": PROFILE})
    assert resp.status_code == 403


def test_put_404s_for_non_owner(setup):
    client, user, other, version, *_ = setup
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": PROFILE}, headers=CSRF)
    assert resp.status_code == 404


def test_reset_restores_generated_profile(setup):
    client, user, other, version, storage, old_path, db = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Changed.")}, headers=CSRF)
    resp = client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == PROFILE["summary"]
    assert body["is_edited"] is False
    db.refresh(version)
    assert version.generated_profile is None and version.edited_at is None


def test_reset_clears_generated_profile_to_sql_null(setup):
    from sqlalchemy import text

    client, user, other, version, storage, old_path, db = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Changed.")}, headers=CSRF)
    client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    # JSON 'null' would read back as None too, but a SQL "IS NULL" query would miss it
    row = db.execute(text("SELECT generated_profile IS NULL FROM resume_versions WHERE id = :id"), {"id": version.id}).scalar()
    assert row in (True, 1)


def test_reset_404s_for_non_owner(setup):
    client, user, other, version, *_ = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Changed.")}, headers=CSRF)
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    assert resp.status_code == 404


def test_failed_commit_removes_the_new_pdf_and_keeps_the_old_one(setup, monkeypatch):
    client, user, other, version, storage, old_path, db = setup
    saved: list[str] = []
    real_save = storage.save

    def tracking_save(content, extension):
        saved.append(real_save(content, extension))
        return saved[-1]

    def failing_commit():
        raise RuntimeError("database went away")

    monkeypatch.setattr(storage, "save", tracking_save)
    monkeypatch.setattr(db, "commit", failing_commit)
    with pytest.raises(RuntimeError):
        client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Lost.")}, headers=CSRF)
    assert len(saved) == 1
    with pytest.raises(FileNotFoundError):
        storage.read(saved[0])
    assert storage.read(old_path) == b"old-pdf"


def test_reset_409s_when_never_edited(setup):
    client, user, other, version, *_ = setup
    resp = client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    assert resp.status_code == 409


def test_get_includes_warnings_only_when_edited(setup):
    client, user, other, version, *_ = setup
    assert client.get(f"/api/resume-versions/{version.id}").json()["data"]["warnings"] == []
    edited = _edited(summary="Kubernetes expert.")
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    warnings = client.get(f"/api/resume-versions/{version.id}").json()["data"]["warnings"]
    assert any(w["term"] == "Kubernetes" for w in warnings)


def test_pdf_inline_flag_sets_inline_disposition(setup):
    client, user, other, version, *_ = setup
    inline = client.get(f"/api/resume-versions/{version.id}/pdf?inline=1")
    download = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert inline.headers["content-disposition"].startswith("inline;")
    assert download.headers["content-disposition"].startswith("attachment;")


def test_reset_rerenders_the_generated_profile_at_the_tailored_floor(setup, monkeypatch):
    from app.pdf.original_style import TEMPLATES

    client, user, other, version, *_ = setup
    template = TEMPLATES["original_style"]
    real = template.render_with_pages
    floors: list[float] = []

    def spy(profile, **kwargs):
        floors.append(kwargs.get("min_body_size", 10.0))
        return real(profile, **kwargs)

    monkeypatch.setattr(template, "render_with_pages", spy)
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Changed.")}, headers=CSRF)
    client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    # user edits render as-is down to 10pt; the generated profile keeps the tailored 10.5pt floor
    assert floors == [10.0, 10.5]
