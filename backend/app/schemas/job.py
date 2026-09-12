from datetime import datetime

from pydantic import BaseModel, Field


class JobSearchParams(BaseModel):
    """Provider-agnostic search input. A concrete JobProvider maps these
    onto whatever its own API expects, ignoring fields it has no
    equivalent for."""

    keywords: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    country: str = "gb"
    salary_min: int | None = None
    salary_max: int | None = None
    job_type: list[str] | None = None  # subset of: full_time, part_time, contract, permanent
    posted_within_days: int | None = None
    page: int = 1
    results_per_page: int = 20


class NormalizedJob(BaseModel):
    """Common job schema every JobProvider normalizes into — matches
    master-prompt's job-provider integration architecture section."""

    external_id: str
    source: str = "adzuna"
    title: str
    company: str
    location: str
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None
    employment_type: str | None = None
    description: str
    requirements: list[str] = []
    skills: list[str] = []
    url: str
    posted_at: datetime | None = None
    remote_type: str | None = None


class JobSearchResult(BaseModel):
    """One page of search results."""

    jobs: list[NormalizedJob]
    total_results: int
    page: int
