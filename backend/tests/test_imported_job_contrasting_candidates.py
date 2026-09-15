"""Same imported job, two structured candidate profiles -- proves the
imported path actually calls the real matching engine (score genuinely
depends on candidate evidence), not a stub that always returns the same
number."""
import json
import uuid
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.core.import_column_detection import detect_columns
from app.core.jd_analysis import analyze_job_description
from app.core.job_import_service import confirm_import
from app.core.job_matching import compute_job_match
from app.models.job import Job
from app.models.user import User, UserRole

STRONG_CANDIDATE = {
    "skills": {"Programming": ["Python", "Machine Learning", "Kubernetes", "AWS"]},
    "experience": [{"title": "Senior AI Engineer", "company": "PriorCo", "start_date": "2018-01", "end_date": None, "description": "Deployed ML models on Kubernetes and AWS using Python."}],
    "education": [{"degree": "MSc Computer Science", "institution": "X", "start_date": "2015", "end_date": "2017"}],
    "projects": [],
}
WEAK_CANDIDATE = {"skills": {}, "experience": [], "education": [], "projects": []}

_JD_TEXT = "Senior AI Engineer needed: strong Python, Machine Learning, Kubernetes, and AWS experience required."


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        return json.dumps({
            "required_skills": ["Python", "Machine Learning", "Kubernetes", "AWS"], "preferred_skills": [],
            "responsibilities": [], "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python", "Kubernetes", "AWS"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_strong_candidate_scores_higher_than_weak_candidate_on_the_same_imported_job(db_session):
    user = User(id=str(uuid.uuid4()), email="contrast@example.com", password_hash="x", full_name="C", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append(["Acme Corp", "Senior AI Engineer", _JD_TEXT])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    analysis = await analyze_job_description(_FakeLLM(), job.description)
    job.analysis = analysis

    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    strong_result = compute_job_match(STRONG_CANDIDATE, user_profile, job, analysis)
    weak_result = compute_job_match(WEAK_CANDIDATE, user_profile, job, analysis)

    assert strong_result["overall_score"] > weak_result["overall_score"]
