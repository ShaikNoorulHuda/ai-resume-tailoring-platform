from datetime import datetime

from pydantic import BaseModel, Field


class JobSearchParams(BaseModel):
    """Provider-agnostic search input. A concrete JobProvider maps these
    onto whatever its own API expects, ignoring fields it has no
    equivalent for.

    `location` is the one value forwarded directly to a provider call (it
    maps 1:1 onto Adzuna's own `where` param); `locations` holds any
    *additional* locations the caller wants included, which
    app/core/job_search.py fans out across as separate provider calls and
    merges — Adzuna's API takes only one location per request. The five
    fields below `job_type` have no Adzuna query parameter at all, so
    app/core/job_search.py applies them as a post-fetch filter over the
    normalized layer instead of forwarding them to AdzunaProvider.search()."""

    keywords: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    locations: list[str] | None = None
    country: str = "gb"
    salary_min: int | None = None
    salary_max: int | None = None
    job_type: list[str] | None = None  # subset of: full_time, part_time, contract, permanent
    posted_within_days: int | None = None
    # No native Adzuna param for any of these five -- filtered post-fetch in
    # app/core/job_search.py, against the same normalized/derived fields the
    # search response already surfaces (job.remote_type, job.experience_level,
    # job.company, job.skills, title/description text).
    remote_types: list[str] | None = None  # subset of: remote, hybrid, on_site
    experience_levels: list[str] | None = None  # subset of: entry, senior, lead, principal
    companies: list[str] | None = None  # case-insensitive substring match against company
    skills: list[str] | None = None  # case-insensitive substring match against title/description/skills
    industries: list[str] | None = None  # case-insensitive substring match against title/description (heuristic)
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
    source_type: str = "native_provider"
    imported_by_user_id: str | None = None
    import_batch_id: str | None = None
    original_source_label: str | None = None
    import_raw: dict | None = None


class JobSearchResult(BaseModel):
    """One page of search results."""

    jobs: list[NormalizedJob]
    total_results: int
    page: int
