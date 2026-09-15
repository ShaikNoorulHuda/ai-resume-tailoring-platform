"""Route A: a NormalizedJob shaped exactly like a real Adzuna response.
Route B: the same JD text imported through the xlsx pipeline. Both funnel
through the SAME upsert_jobs -> analyze_job_description -> compute_job_match
call chain, so any difference here is a real bug, not acceptable variance —
there is no LLM call whose response could legitimately differ between the
two routes (compute_job_match's input is byte-identical either way)."""
import json
import uuid
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.core.import_column_detection import detect_columns
from app.core.import_normalizer import normalize_row
from app.core.job_import_service import confirm_import
from app.core.job_matching import compute_job_match
from app.core.jd_analysis import analyze_job_description
from app.core.job_upsert import upsert_jobs
from app.models.user import User, UserRole
from app.schemas.job import NormalizedJob

FIXTURE_TITLE = "Senior AI Engineer"
FIXTURE_COMPANY = "Acme Corp"
FIXTURE_LOCATION = "London"
FIXTURE_DESCRIPTION = "We need a Senior AI Engineer with strong Python and Machine Learning experience."

CANDIDATE_PROFILE = {
    "skills": {"Programming": ["Python", "Machine Learning"]},
    "experience": [{"title": "AI Engineer", "company": "PriorCo", "start_date": "2020-01", "end_date": None, "description": "Built ML systems in Python."}],
    "education": [], "projects": [],
}


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        return json.dumps({
            "required_skills": ["Python", "Machine Learning"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_native_and_imported_versions_of_the_same_job_produce_identical_results(db_session):
    user = User(id=str(uuid.uuid4()), email="consistency@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    # Route A: native.
    native = NormalizedJob(
        external_id="native-1", source="adzuna", title=FIXTURE_TITLE, company=FIXTURE_COMPANY,
        location=FIXTURE_LOCATION, description=FIXTURE_DESCRIPTION, url="https://adzuna.example/1",
    )
    native_job = upsert_jobs(db_session, [native])[0]

    # Route B: one-row xlsx import.
    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Location", "Full Job Description"])
    ws.append([FIXTURE_COMPANY, FIXTURE_TITLE, FIXTURE_LOCATION, FIXTURE_DESCRIPTION])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Location", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    from app.models.job import Job
    imported_job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    # Same normalized fields.
    assert imported_job.title == native_job.title
    assert imported_job.company == native_job.company
    assert imported_job.location == native_job.location
    assert imported_job.description == native_job.description

    # Same JD analysis (same function, same input text).
    llm = _FakeLLM()
    native_analysis = await analyze_job_description(llm, native_job.description)
    imported_analysis = await analyze_job_description(llm, imported_job.description)
    assert native_analysis == imported_analysis

    native_job.analysis = native_analysis
    imported_job.analysis = imported_analysis

    # Same match score/categories/requirements for the same candidate.
    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    native_match = compute_job_match(CANDIDATE_PROFILE, user_profile, native_job, native_analysis)
    imported_match = compute_job_match(CANDIDATE_PROFILE, user_profile, imported_job, imported_analysis)
    assert native_match == imported_match
