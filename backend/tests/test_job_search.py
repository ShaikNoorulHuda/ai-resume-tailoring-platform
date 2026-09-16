import pytest

from app.core import job_search
from app.core.job_provider import JobProvider
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def _job(external_id, **overrides):
    defaults = dict(
        external_id=external_id, source="adzuna", title="Engineer", company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
    )
    defaults.update(overrides)
    return NormalizedJob(**defaults)


class ScriptedProvider(JobProvider):
    """Returns one canned JobSearchResult per call, in order, and records
    every JobSearchParams it was called with -- lets a test assert both
    what job_search.search() fed back to the provider and how it combined
    the provider's responses."""

    def __init__(self, results: list[JobSearchResult]):
        self._results = list(results)
        self.calls: list[JobSearchParams] = []

    async def search(self, params: JobSearchParams) -> JobSearchResult:
        self.calls.append(params)
        return self._results.pop(0)


@pytest.mark.asyncio
async def test_fast_path_calls_provider_exactly_once_unfiltered():
    provider = ScriptedProvider([JobSearchResult(jobs=[_job("1")], total_results=1, page=1)])
    params = JobSearchParams(keywords="engineer")
    result = await job_search.search(provider, params)
    assert len(provider.calls) == 1
    assert provider.calls[0] is params  # unchanged object, not a copy -- proves the fast path is a passthrough
    assert result.total_results == 1
    assert result.jobs[0].external_id == "1"


@pytest.mark.asyncio
async def test_fast_path_used_for_single_explicit_location():
    provider = ScriptedProvider([JobSearchResult(jobs=[_job("1")], total_results=1, page=1)])
    params = JobSearchParams(location="London")
    await job_search.search(provider, params)
    assert len(provider.calls) == 1
    assert provider.calls[0].location == "London"


@pytest.mark.asyncio
async def test_remote_types_filters_out_non_matching_jobs():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[_job("1", remote_type="remote"), _job("2", remote_type="on_site")],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(remote_types=["remote"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]
    assert result.total_results == 1  # exact count of the filtered set, not the provider's raw total


@pytest.mark.asyncio
async def test_experience_levels_filters_by_recomputed_level():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[_job("1", title="Senior Engineer"), _job("2", title="Graduate Engineer")],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(experience_levels=["senior"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.asyncio
async def test_companies_filter_is_case_insensitive_substring():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[_job("1", company="Acme Corp"), _job("2", company="Globex")],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(companies=["acme"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.asyncio
async def test_skills_filter_matches_title_description_or_skills_list():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[
                    _job("1", description="Work with Python and FastAPI.", skills=[]),
                    _job("2", description="No relevant tech mentioned.", skills=["Java"]),
                ],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(skills=["Python"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.asyncio
async def test_industries_filter_is_a_text_heuristic_not_fabricated_field():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[
                    _job("1", description="Join our fintech payments team."),
                    _job("2", description="Join our healthcare research team."),
                ],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(industries=["fintech"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.asyncio
async def test_combined_filters_are_all_required():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[
                    _job("1", title="Senior Engineer", remote_type="remote", company="Acme"),
                    _job("2", title="Senior Engineer", remote_type="on_site", company="Acme"),
                ],
                total_results=2, page=1,
            ),
            JobSearchResult(jobs=[], total_results=2, page=2),
        ]
    )
    params = JobSearchParams(remote_types=["remote"], experience_levels=["senior"], companies=["acme"])
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.asyncio
async def test_multi_location_fan_out_merges_and_dedupes_by_source_and_external_id():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[_job("1", remote_type="on_site"), _job("shared", remote_type="on_site")],
                total_results=2, page=1,
            ),
            JobSearchResult(
                jobs=[_job("2", remote_type="on_site"), _job("shared", remote_type="on_site")],
                total_results=2, page=1,
            ),
        ]
    )
    params = JobSearchParams(location="London", locations=["Manchester"], remote_types=["on_site"])
    result = await job_search.search(provider, params)
    ids = sorted(j.external_id for j in result.jobs)
    assert ids == ["1", "2", "shared"]  # "shared" counted once despite appearing in both locations
    assert len(provider.calls) == 2
    assert {c.location for c in provider.calls} == {"London", "Manchester"}


@pytest.mark.asyncio
async def test_multi_location_caps_at_max_locations():
    results = [JobSearchResult(jobs=[], total_results=0, page=1) for _ in range(job_search.MAX_LOCATIONS)]
    provider = ScriptedProvider(results)
    params = JobSearchParams(
        location="A", locations=["B", "C", "D", "E"], remote_types=["remote"]
    )
    await job_search.search(provider, params)
    assert len(provider.calls) == job_search.MAX_LOCATIONS


@pytest.mark.asyncio
async def test_locally_filtered_results_are_repaginated_by_requested_page_size():
    provider = ScriptedProvider(
        [
            JobSearchResult(
                jobs=[_job(str(i), remote_type="remote") for i in range(5)], total_results=5, page=1
            ),
            JobSearchResult(jobs=[], total_results=5, page=2),
        ]
    )
    params = JobSearchParams(remote_types=["remote"], page=2, results_per_page=2)
    result = await job_search.search(provider, params)
    assert [j.external_id for j in result.jobs] == ["2", "3"]  # page 2 of a 2-per-page slice
    assert result.page == 2
    assert result.total_results == 5


@pytest.mark.asyncio
async def test_unfiltered_multi_location_keeps_providers_own_total_summed():
    provider = ScriptedProvider(
        [
            JobSearchResult(jobs=[_job("1")], total_results=10, page=1),
            JobSearchResult(jobs=[_job("2")], total_results=20, page=1),
        ]
    )
    params = JobSearchParams(location="London", locations=["Manchester"])
    result = await job_search.search(provider, params)
    assert result.total_results == 30


@pytest.mark.asyncio
async def test_unfiltered_multi_location_subtracts_known_duplicates_from_summed_total():
    provider = ScriptedProvider(
        [
            JobSearchResult(jobs=[_job("1"), _job("shared")], total_results=10, page=1),
            JobSearchResult(jobs=[_job("2"), _job("shared")], total_results=20, page=1),
        ]
    )
    params = JobSearchParams(location="London", locations=["Manchester"])
    result = await job_search.search(provider, params)
    ids = sorted(j.external_id for j in result.jobs)
    assert ids == ["1", "2", "shared"]
    # "shared" was counted once in each location's own provider total (10 + 20)
    # but it's the same real job -- the overcount from that proven duplicate
    # must be removed, not just merged away in the returned jobs list.
    assert result.total_results == 29
