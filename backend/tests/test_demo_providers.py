import json

import pytest

from app.core.demo_providers import (
    DEMO_JOBS,
    DemoJobProvider,
    DemoLLMProvider,
    analyze_job_description_text,
)
from app.core.jd_analysis import JD_ANALYSIS_KEYS
from app.core.tailoring import validate_no_fabrication
from app.schemas.job import JobSearchParams


# ---------------------------------------------------------------------------
# DemoLLMProvider / JD analysis: real, input-driven, not canned
# ---------------------------------------------------------------------------

_JD_A = """We are hiring a Senior Data Engineer. You will build and maintain
our Spark and Airflow pipelines on AWS. 5+ years of experience with Python
and SQL required. Bachelor's degree in Computer Science preferred.
Experience with Kafka is a plus. Strong communication skills required."""

_JD_B = """Looking for a Computer Vision Engineer to design real-time
object detection systems using PyTorch and OpenCV. You will deploy models
to production with CUDA and Docker. 3+ years of experience required.
AWS Certified is a bonus. Excellent teamwork and mentoring skills."""


def test_jd_analysis_returns_exactly_the_expected_keys():
    result = analyze_job_description_text(_JD_A)
    assert set(result.keys()) == set(JD_ANALYSIS_KEYS)
    for value in result.values():
        assert isinstance(value, list)
        assert all(isinstance(item, str) for item in value)


def test_jd_analysis_differs_for_genuinely_different_input():
    """The whole point of DemoLLMProvider over fake_providers.FakeLLMProvider:
    different JD text must produce different analysis, not one fixed canned
    response."""
    result_a = analyze_job_description_text(_JD_A)
    result_b = analyze_job_description_text(_JD_B)
    assert result_a != result_b
    assert "Spark" in result_a["technologies"] or "Airflow" in result_a["technologies"]
    assert "PyTorch" in result_b["technologies"] or "OpenCV" in result_b["technologies"]


def test_jd_analysis_extracts_real_years_of_experience():
    result = analyze_job_description_text(_JD_A)
    assert any("5" in req for req in result["experience_requirements"])


def test_jd_analysis_separates_preferred_from_required_skills():
    result = analyze_job_description_text(_JD_A)
    # Kafka is explicitly flagged "a plus" in the JD text -- must land in
    # preferred, not required.
    assert "Kafka" in result["preferred_skills"]
    assert "Kafka" not in result["required_skills"]


def test_jd_analysis_extracts_soft_skills_and_certifications():
    result = analyze_job_description_text(_JD_B)
    assert "AWS Certified" in result["certifications"]
    assert any(s in result["soft_skills"] for s in ("teamwork", "mentoring"))


@pytest.mark.asyncio
async def test_demo_llm_provider_dispatches_jd_analysis_by_system_prompt():
    provider = DemoLLMProvider()
    response = await provider.complete(system="You are a job description analyzer.", user=_JD_A)
    parsed = json.loads(response)
    assert set(parsed.keys()) == set(JD_ANALYSIS_KEYS)


@pytest.mark.asyncio
async def test_demo_llm_provider_tailor_reorders_by_jd_relevance_and_never_fabricates():
    resume_profile = {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
        "summary": "Engineer.",
        "education": [{"degree": "BSc CS", "institution": "Uni", "start_date": "2016", "end_date": "2020"}],
        "experience": [
            {
                "title": "Frontend Developer", "company": "WebCo", "start_date": "2020", "end_date": "2022",
                "description": "Built React UIs with CSS and design systems.",
            },
            {
                "title": "Data Engineer", "company": "DataCo", "start_date": "2022", "end_date": "Present",
                "description": "Built Spark and Airflow pipelines on AWS using Python and SQL.",
            },
        ],
        "projects": [],
        "skills": {"programming": ["Python", "SQL"], "data": ["Spark", "Airflow"], "cloud": ["AWS"], "ai_ml": [], "databases": [], "tools": []},
        "certifications": [], "languages": [], "achievements": [],
    }
    jd_analysis = analyze_job_description_text(_JD_A)

    provider = DemoLLMProvider()
    resume_profile["projects"] = ["React UI kit | 2021\nBuilt a design system in React.", "Spark ETL | 2023\nBuilt Spark and Airflow pipelines on AWS."]
    user_prompt = json.dumps(
        {
            "job": jd_analysis,
            "summary": resume_profile["summary"],
            "entries": [
                {"id": "e0", "type": "experience", "heading": "Frontend Developer – WebCo"},
                {"id": "e1", "type": "experience", "heading": "Data Engineer – DataCo"},
                {"id": "p0", "type": "project", "heading": "React UI kit | 2021"},
                {"id": "p1", "type": "project", "heading": "Spark ETL | 2023"},
            ],
            "bullets": [
                {"id": "e0.0", "entry": "e0", "text": resume_profile["experience"][0]["description"]},
                {"id": "e1.0", "entry": "e1", "text": resume_profile["experience"][1]["description"]},
                {"id": "p0.0", "entry": "p0", "text": "Built a design system in React."},
                {"id": "p1.0", "entry": "p1", "text": "Built Spark and Airflow pipelines on AWS."},
            ],
            "skills": resume_profile["skills"],
        }
    )
    response = await provider.complete(system="You are a resume tailoring assistant.", user=user_prompt)
    llm_output = json.loads(response)

    # The Spark ETL project (index 1) genuinely overlaps more with this
    # Data Engineer JD than the React one (index 0) -- must be ranked
    # first, not left in original index order.
    assert llm_output["projects_order"][0] == 1
    # every bullet echoed verbatim -- nothing invented
    assert {b["id"]: b["text"] for b in llm_output["bullets"]}["e1.0"] == resume_profile["experience"][1]["description"]

    from app.core.tailoring import _merge

    tailored, _report = _merge(resume_profile, llm_output, jd_analysis=jd_analysis)
    violations = validate_no_fabrication(tailored, resume_profile)
    assert violations == []
    assert tailored["projects"][0].startswith("Spark ETL")


@pytest.mark.asyncio
async def test_demo_llm_provider_tailor_never_invents_a_skill():
    resume_profile = {
        "personal_information": {}, "summary": "S", "education": [], "experience": [],
        "projects": [], "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
        "certifications": [], "languages": [], "achievements": [],
    }
    jd_analysis = analyze_job_description_text(_JD_B)  # PyTorch/OpenCV/CUDA -- none in resume_profile's skills
    provider = DemoLLMProvider()
    user_prompt = json.dumps(
        {
            "job": jd_analysis, "summary": "S", "entries": [],
            "bullets": [], "skills": resume_profile["skills"],
        }
    )
    response = await provider.complete(system="You are a resume tailoring assistant.", user=user_prompt)
    llm_output = json.loads(response)
    assert llm_output["skills"] == resume_profile["skills"]  # echoed verbatim, nothing added


# ---------------------------------------------------------------------------
# DemoJobProvider: real dataset, real filtering, real pagination
# ---------------------------------------------------------------------------


def test_demo_job_dataset_has_at_least_30_jobs_with_full_field_coverage():
    assert len(DEMO_JOBS) >= 30
    for job in DEMO_JOBS:
        assert job.title
        assert job.company
        assert job.location
        assert job.salary_min is not None and job.salary_max is not None
        assert job.currency
        assert job.employment_type
        assert job.description
        assert job.skills
        assert job.posted_at is not None
        assert job.remote_type in ("remote", "hybrid", "on_site")
        assert job.source == "demo"


def test_demo_job_dataset_covers_the_required_role_variety():
    titles = " | ".join(job.title for job in DEMO_JOBS).lower()
    for role_keyword in (
        "ai engineer", "ml engineer", "data scientist", "data engineer", "analytics engineer",
        "bi analyst", "data analyst", "software engineer", "nlp engineer", "computer vision", "mlops",
    ):
        assert role_keyword in titles, f"missing role variety for {role_keyword!r}"


def test_demo_job_dataset_has_deduplicated_external_ids():
    ids = [job.external_id for job in DEMO_JOBS]
    assert len(ids) == len(set(ids))


@pytest.mark.asyncio
async def test_demo_job_provider_keyword_filter_actually_changes_results():
    provider = DemoJobProvider()
    all_results = await provider.search(JobSearchParams(results_per_page=100))
    filtered = await provider.search(JobSearchParams(keywords="Computer Vision", results_per_page=100))
    assert 0 < filtered.total_results < all_results.total_results
    assert all("computer vision" in job.title.lower() or "computer vision" in job.description.lower() for job in filtered.jobs)


@pytest.mark.asyncio
async def test_demo_job_provider_location_filter_actually_changes_results():
    provider = DemoJobProvider()
    filtered = await provider.search(JobSearchParams(location="London", results_per_page=100))
    assert filtered.total_results > 0
    assert all("london" in job.location.lower() for job in filtered.jobs)


@pytest.mark.asyncio
async def test_demo_job_provider_salary_filter_actually_changes_results():
    provider = DemoJobProvider()
    all_results = await provider.search(JobSearchParams(results_per_page=100))
    high_salary = await provider.search(JobSearchParams(salary_min=140000, results_per_page=100))
    assert 0 < high_salary.total_results < all_results.total_results
    assert all((job.salary_max or 0) >= 140000 for job in high_salary.jobs)


@pytest.mark.asyncio
async def test_demo_job_provider_posted_within_days_actually_changes_results():
    provider = DemoJobProvider()
    all_results = await provider.search(JobSearchParams(results_per_page=100))
    recent = await provider.search(JobSearchParams(posted_within_days=7, results_per_page=100))
    assert 0 < recent.total_results < all_results.total_results


@pytest.mark.asyncio
async def test_demo_job_provider_job_type_filter_actually_changes_results():
    provider = DemoJobProvider()
    all_results = await provider.search(JobSearchParams(results_per_page=100))
    contract_only = await provider.search(JobSearchParams(job_type=["contract"], results_per_page=100))
    assert 0 < contract_only.total_results < all_results.total_results
    assert all("contract" in (job.employment_type or "") for job in contract_only.jobs)


@pytest.mark.asyncio
async def test_demo_job_provider_pagination_is_real_not_client_side():
    provider = DemoJobProvider()
    page1 = await provider.search(JobSearchParams(page=1, results_per_page=5))
    page2 = await provider.search(JobSearchParams(page=2, results_per_page=5))
    assert len(page1.jobs) == 5
    assert len(page2.jobs) == 5
    assert {j.external_id for j in page1.jobs}.isdisjoint({j.external_id for j in page2.jobs})
    assert page1.total_results == page2.total_results == len(DEMO_JOBS)


@pytest.mark.asyncio
async def test_demo_job_provider_supports_job_search_orchestrator_local_filters():
    """The real integration point: app/core/job_search.py applies
    remote/hybrid/experience/company/skills/industry filters ON TOP of
    whatever the provider returns -- proves DemoJobProvider works as a
    drop-in provider for that orchestrator, not just in isolation."""
    from app.core import job_search

    provider = DemoJobProvider()
    result = await job_search.search(
        provider, JobSearchParams(remote_types=["remote"], results_per_page=100)
    )
    assert result.total_results > 0
    assert all(job.remote_type == "remote" for job in result.jobs)
