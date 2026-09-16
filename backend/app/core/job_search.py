"""Orchestrates a job search across the provider-agnostic layer.

Sits between the route (app/api/jobs.py) and a JobProvider
(app/core/job_provider.py). Two things AdzunaProvider.search() alone can't
do, both real P1 gaps in the original filter architecture:

1. Multiple locations. Adzuna's `where` query param accepts exactly one
   value per request, so a search across several locations means several
   provider calls, merged and deduped here.
2. Filters with no Adzuna query parameter at all: remote/hybrid/on-site,
   experience level, company, skills, industry. These are applied here as
   a post-fetch filter over the normalized layer -- against the same
   derived fields the search response already surfaces (job.remote_type
   from job_provider.py's own keyword heuristic, job.experience_level from
   app/core/experience_level.py, company/skills/title/description as
   provider returned them). Nothing here invents a value a job doesn't
   already carry.

Honesty limitation, stated plainly rather than glossed over: when any of
the five provider-blind filters is active, this is a best-effort search
over the first MAX_PROVIDER_PAGES_PER_LOCATION provider pages per location,
not the provider's entire corpus. Unbounded fan-out against a real,
rate-limited, metered third-party API on every filtered request isn't a
reasonable trade for exhaustiveness -- total_results in that case is the
exact count of *this filtered candidate set*, not an estimate of a larger
unseen corpus.

The fast path (no provider-blind filter, zero or one location) makes
exactly the one provider.search() call the route always made before this
module existed, with the provider's own total_results/page passed straight
through -- unfiltered searches keep provider-native pagination.
"""

from app.core.experience_level import experience_level
from app.core.job_provider import JobProvider
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob

MAX_LOCATIONS = 3
MAX_PROVIDER_PAGES_PER_LOCATION = 2
FAN_OUT_PAGE_SIZE = 50  # Adzuna's own max results_per_page -- widen the net before filtering/re-paginating locally.

VALID_REMOTE_TYPES = frozenset({"remote", "hybrid", "on_site"})
# Matches app/core/experience_level.py's actual output values -- that
# heuristic deliberately never infers "mid" (no reliable keyword for it),
# so this filter's vocabulary doesn't invent one either.
VALID_EXPERIENCE_LEVELS = frozenset({"entry", "senior", "lead", "principal"})


def needs_local_filtering(params: JobSearchParams) -> bool:
    """True when any filter with no Adzuna query parameter is active --
    the route needs this to decide, before searching, whether locally
    filtered results might legitimately be an empty page even though the
    provider itself found matches."""
    return bool(
        params.remote_types or params.experience_levels or params.companies or params.skills or params.industries
    )


def _effective_locations(params: JobSearchParams) -> list[str]:
    """`location` first (the primary field, unchanged from before this
    module existed), then any extra `locations`, deduped and capped at
    MAX_LOCATIONS to bound provider call fan-out."""
    result: list[str] = []
    if params.location:
        result.append(params.location)
    for loc in params.locations or []:
        if loc and loc not in result:
            result.append(loc)
    return result[:MAX_LOCATIONS]


def _matches_local_filters(job: NormalizedJob, params: JobSearchParams) -> bool:
    if params.remote_types and job.remote_type not in params.remote_types:
        return False
    if params.experience_levels:
        level = experience_level(job.title, job.description)
        if level not in params.experience_levels:
            return False
    if params.companies:
        haystack = job.company.lower()
        if not any(c.lower() in haystack for c in params.companies if c):
            return False
    if params.skills:
        haystack = f"{job.title} {job.description} {' '.join(job.skills)}".lower()
        if not any(s.lower() in haystack for s in params.skills if s):
            return False
    if params.industries:
        haystack = f"{job.title} {job.description}".lower()
        if not any(i.lower() in haystack for i in params.industries if i):
            return False
    return True


async def search(provider: JobProvider, params: JobSearchParams) -> JobSearchResult:
    locations = _effective_locations(params)
    local_filter = needs_local_filtering(params)

    # Fast path: identical to calling provider.search(params) directly --
    # every pre-existing caller/test that never sets locations/*_types/etc.
    # takes this branch and sees unchanged behavior.
    if not local_filter and len(locations) <= 1:
        loc = locations[0] if locations else None
        if loc == params.location:
            return await provider.search(params)
        return await provider.search(params.model_copy(update={"location": loc}))

    seen_keys: set[tuple[str, str]] = set()
    candidates: list[NormalizedJob] = []
    provider_total = 0
    duplicate_count = 0  # jobs seen again under a different location's search -- proven double-counted in provider_total
    pages_per_location = MAX_PROVIDER_PAGES_PER_LOCATION if local_filter else 1

    for loc in locations or [None]:
        for page_num in range(1, pages_per_location + 1):
            page_params = params.model_copy(
                update={"location": loc, "page": page_num, "results_per_page": FAN_OUT_PAGE_SIZE}
            )
            result = await provider.search(page_params)
            if page_num == 1:
                # Sum of each location's own corpus-wide count -- a real
                # figure, never fabricated, but each location counts a job
                # that also matches another location's search on its own
                # total, so duplicate_count below corrects the overcount for
                # every such duplicate this fan-out actually observed.
                provider_total += result.total_results
            for job in result.jobs:
                key = (job.source, job.external_id)
                if key in seen_keys:
                    duplicate_count += 1
                    continue
                seen_keys.add(key)
                candidates.append(job)
            if len(result.jobs) < FAN_OUT_PAGE_SIZE:
                break  # this location's provider pages are exhausted

    if local_filter:
        candidates = [job for job in candidates if _matches_local_filters(job, params)]
        total_results = len(candidates)  # exact count of this filtered set, not a corpus estimate
    else:
        total_results = provider_total - duplicate_count

    start = (params.page - 1) * params.results_per_page
    end = start + params.results_per_page
    return JobSearchResult(jobs=candidates[start:end], total_results=total_results, page=params.page)
