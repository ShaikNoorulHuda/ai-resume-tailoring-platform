"""Regression: glyph bullets without closing punctuation must stay separate
bullets all the way through select -> tailor -> page fit -> edit -> the
review page's "left out" view (they used to be glued into one bullet the
first time the backend re-joined them)."""

import copy
import uuid
from io import BytesIO

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.api.job_descriptions import router as jd_router
from app.api.resume_versions import router as versions_router
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.rate_limit import limiter
from app.core.resume_text import join_bullets, split_bullets, split_project
from app.core.security import create_access_token
from app.core.selection import fit_to_two_pages, select
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

ANALYSIS = {
    "required_skills": ["Python", "Docker"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": ["SQL"], "certifications": [], "keywords": [], "soft_skills": [],
}

ML_BULLETS = [
    "Built Python APIs",
    "Deployed Docker services",
    "Wrote SQL reports",
    "Automated Python data checks",
    "Packaged Docker images for SQL jobs",
    "Tuned Python batch jobs",
    "Organised team offsites",
    "Planned sprint ceremonies",
]


def _master() -> dict:
    return {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
        "summary": "Engineer building Python services.",
        "education": [{"degree": "BSc Computer Science", "institution": "Uni", "start_date": "2014", "end_date": "2017"}],
        "experience": [
            {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
             "description": "\n".join(f"• {b}" for b in ML_BULLETS)},
            {"title": "Barista", "company": "Cafe", "start_date": "2016", "end_date": "2019",
             "description": "• Served coffee\n• Handled cash\n• Cleaned machines"},
        ],
        "projects": [
            "Chatbot\n• Built Python chatbot\n• Deployed it with Docker",
            "Reports\n• Wrote SQL dashboards\n• Scheduled Python exports",
        ],
        "skills": {"programming": ["Python", "SQL"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": ["Docker"]},
        "certifications": [], "languages": [], "achievements": [],
    }


class _EchoLLM(LLMProvider):
    """Returns nothing usable, so every source bullet is kept verbatim —
    the join/split round trip is what's under test, not the rewrite."""

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        return "{}"


def test_select_keeps_unpunctuated_glyph_bullets_separate():
    selected, selection = select(_master(), ANALYSIS)
    kept = split_bullets(selected["experience"][0]["description"])
    assert len(kept) == 6
    assert set(kept) <= set(ML_BULLETS)
    assert split_bullets(selected["experience"][1]["description"]) == ["Served coffee", "Handled cash"]
    assert split_project(selected["projects"][0]) == ("Chatbot", ["Built Python chatbot", "Deployed it with Docker"])
    left_out = [o["content"] for o in selection["omitted"] if o["kind"] == "experience_bullet"]
    assert sorted(left_out) == sorted(["Organised team offsites", "Planned sprint ceremonies", "Cleaned machines"])


def test_fit_drops_single_unpunctuated_bullets():
    selected, _ = select(_master(), ANALYSIS)
    source = set(ML_BULLETS) | {"Served coffee", "Handled cash"}

    def bullets(profile):
        return [b for e in profile["experience"] for b in split_bullets(e["description"])]

    before = bullets(selected)
    assert len(before) == 8

    def render(profile):
        return b"%PDF", 1 if len(bullets(profile)) <= 6 else 3

    result = fit_to_two_pages(selected, ANALYSIS, render)
    after = bullets(result.profile)
    assert len(result.dropped) == 2
    assert len(after) == 6 and set(after) <= source
    assert {d["content"] for d in result.dropped} == set(before) - set(after)


@pytest.fixture()
def client(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="flow@example.com", password_hash="x", full_name="Flow", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    db_session.add(Resume(user_id=user.id, original_filename="cv.pdf", file_type="pdf", file_size_bytes=1,
                          storage_path="cv.pdf", structured_profile=_master(), field_provenance=None))
    jd = JobDescription(user_id=user.id, title="Python Role", source="pasted", raw_text="Python role.", analysis=ANALYSIS)
    db_session.add(jd)
    db_session.commit()

    storage = LocalStorage(str(tmp_path))
    llm = _EchoLLM()
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    c = TestClient(app)
    c.cookies.set("access_token", create_access_token(user.id))
    return c, jd, storage, db_session


def test_unpunctuated_bullets_survive_tailor_edit_and_left_out_view(client):
    c, jd, storage, db = client
    resp = c.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]

    stored = split_bullets(body["structured_profile"]["experience"][0]["description"])
    assert len(stored) == 6, stored
    assert all(b in ML_BULLETS for b in stored)
    assert body["page_count"] <= 2
    version = db.get(ResumeVersion, body["id"])
    pdf_text = " ".join(p.extract_text() for p in PdfReader(BytesIO(storage.read(version.pdf_storage_path))).pages)
    assert "Built Python APIs" in pdf_text and "Built Python APIs Deployed" not in pdf_text

    omitted = body["tailoring_report"]["selection"]["omitted"]
    offsites = next(o for o in omitted if o["content"] == "Organised team offsites")

    # Add it back the way the review page does, then save.
    edited = copy.deepcopy(body["structured_profile"])
    edited["experience"][0]["description"] = join_bullets([*stored, offsites["content"]])
    resp = c.put(f"/api/resume-versions/{body['id']}", json={"structured_profile": edited}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    saved = resp.json()["data"]
    assert split_bullets(saved["structured_profile"]["experience"][0]["description"]) == [*stored, "Organised team offsites"]

    view = c.get(f"/api/resume-versions/{body['id']}").json()["data"]
    left_out = [o["content"] for o in view["tailoring_report"]["selection"]["omitted"]]
    assert "Organised team offsites" not in left_out
    assert "Planned sprint ceremonies" in left_out
    # Nothing the user kept shows up as "removed by you".
    assert not [o for o in view["tailoring_report"]["selection"]["omitted"] if o["reason"] == "removed_by_you"]
