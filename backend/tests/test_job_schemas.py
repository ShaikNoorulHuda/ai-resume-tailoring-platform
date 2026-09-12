import pytest
from pydantic import ValidationError

from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def test_job_search_params_defaults():
    params = JobSearchParams()
    assert params.keywords is None
    assert params.location is None
    assert params.country == "gb"
    assert params.salary_min is None
    assert params.salary_max is None
    assert params.job_type is None
    assert params.posted_within_days is None
    assert params.page == 1
    assert params.results_per_page == 20


def test_job_search_params_accepts_overrides():
    params = JobSearchParams(
        keywords="data scientist", location="London", country="us",
        salary_min=50000, salary_max=90000, job_type=["full_time", "contract"],
        posted_within_days=7, page=2, results_per_page=50,
    )
    assert params.keywords == "data scientist"
    assert params.country == "us"
    assert params.job_type == ["full_time", "contract"]


def test_job_search_params_keywords_over_max_length_rejected():
    with pytest.raises(ValidationError):
        JobSearchParams(keywords="a" * 201)


def test_job_search_params_keywords_at_max_length_accepted():
    params = JobSearchParams(keywords="a" * 200)
    assert len(params.keywords) == 200


def test_job_search_params_location_over_max_length_rejected():
    with pytest.raises(ValidationError):
        JobSearchParams(location="a" * 201)


def test_job_search_params_location_at_max_length_accepted():
    params = JobSearchParams(location="a" * 200)
    assert len(params.location) == 200


def test_normalized_job_requires_core_fields():
    with pytest.raises(ValidationError):
        NormalizedJob()


def test_normalized_job_optional_fields_default_empty_or_none():
    job = NormalizedJob(
        external_id="123", title="Data Scientist", company="Acme",
        location="London", description="Build models.", url="https://example.com/job/123",
    )
    assert job.source == "adzuna"
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.currency is None
    assert job.employment_type is None
    assert job.requirements == []
    assert job.skills == []
    assert job.posted_at is None
    assert job.remote_type is None


def test_job_search_result_wraps_a_page_of_jobs():
    job = NormalizedJob(
        external_id="1", title="Engineer", company="Acme", location="London",
        description="Build things.", url="https://example.com/job/1",
    )
    result = JobSearchResult(jobs=[job], total_results=42, page=1)
    assert result.jobs == [job]
    assert result.total_results == 42
    assert result.page == 1
