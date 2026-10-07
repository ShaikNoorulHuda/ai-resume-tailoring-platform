from datetime import datetime, timezone

import httpx
import pytest

from app.core.job_provider import AdzunaProvider, JobProviderError, get_job_provider
from app.core.provider_settings import ProviderDisabledError, get_or_create
from app.schemas.job import JobSearchParams

ADZUNA_RESPONSE_FULL = {
    "count": 1,
    "results": [
        {
            "id": "123456",
            "title": "Senior Data Scientist",
            "company": {"display_name": "Acme Corp"},
            "location": {"display_name": "London, UK"},
            "salary_min": 60000.0,
            "salary_max": 80000.0,
            "contract_time": "full_time",
            "contract_type": "permanent",
            "description": "Build ML models for a growing team.",
            "redirect_url": "https://www.adzuna.co.uk/jobs/123456",
            "created": "2026-08-01T09:30:00Z",
        }
    ],
}

ADZUNA_RESPONSE_SPARSE = {
    "count": 1,
    "results": [
        {
            "id": "999",
            "title": "Analyst",
            "company": {"display_name": "Beta Ltd"},
            "location": {"display_name": "Manchester, UK"},
            "description": "Analyze data.",
            "redirect_url": "https://www.adzuna.co.uk/jobs/999",
        }
    ],
}

ADZUNA_RESPONSE_EMPTY = {"count": 0, "results": []}


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_search_maps_params_to_adzuna_query_and_url():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json=ADZUNA_RESPONSE_EMPTY)

    provider = AdzunaProvider(app_id="id123", app_key="key456")
    params = JobSearchParams(
        keywords="data scientist", location="London", country="gb",
        salary_min=50000, salary_max=90000, job_type=["full_time", "contract"],
        posted_within_days=7, page=2, results_per_page=10,
    )
    client = _client(handler)
    await provider.search(params, http_client=client)
    await client.aclose()

    assert "/v1/api/jobs/gb/search/2" in captured["url"]
    assert "app_id=id123" in captured["url"]
    assert "app_key=key456" in captured["url"]
    assert "what=data" in captured["url"] or "what=data+scientist" in captured["url"]
    assert "where=London" in captured["url"]
    assert "salary_min=50000" in captured["url"]
    assert "salary_max=90000" in captured["url"]
    assert "full_time=1" in captured["url"]
    assert "contract=1" in captured["url"]
    assert "part_time" not in captured["url"]
    assert "permanent" not in captured["url"]
    assert "max_days_old=7" in captured["url"]
    assert "results_per_page=10" in captured["url"]


@pytest.mark.asyncio
async def test_search_normalizes_a_full_job_entry():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert result.total_results == 1
    assert result.page == 1
    job = result.jobs[0]
    assert job.external_id == "123456"
    assert job.source == "adzuna"
    assert job.title == "Senior Data Scientist"
    assert job.company == "Acme Corp"
    assert job.location == "London, UK"
    assert job.salary_min == 60000.0
    assert job.salary_max == 80000.0
    assert job.currency == "GBP"
    assert job.employment_type == "full_time_permanent"
    assert job.url == "https://www.adzuna.co.uk/jobs/123456"
    assert job.posted_at == datetime(2026, 8, 1, 9, 30, tzinfo=timezone.utc)
    assert job.requirements == []
    assert job.skills == []


@pytest.mark.asyncio
async def test_search_normalizes_currency_by_country():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="us"), http_client=client)
    await client.aclose()

    assert result.jobs[0].currency == "USD"


@pytest.mark.asyncio
async def test_search_handles_missing_optional_fields_without_raising():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_SPARSE)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    job = result.jobs[0]
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.employment_type is None
    assert job.posted_at is None


@pytest.mark.asyncio
async def test_search_returns_empty_result_set():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_EMPTY)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()

    assert result.jobs == []
    assert result.total_results == 0


@pytest.mark.asyncio
async def test_search_raises_on_non_2xx_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid app_id/app_key"})

    provider = AdzunaProvider(app_id="bad", app_key="bad")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="401"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_malformed_response_missing_results():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0})

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="results"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_raises_on_non_list_results():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0, "results": None})

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="results"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_skips_non_dict_entries_in_results():
    response = {
        "count": 2,
        "results": [
            ADZUNA_RESPONSE_FULL["results"][0],
            "not a job object",
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert len(result.jobs) == 1
    job = result.jobs[0]
    assert job.external_id == "123456"
    assert job.title == "Senior Data Scientist"
    assert job.company == "Acme Corp"


@pytest.mark.asyncio
async def test_search_raises_on_non_json_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="JSON"):
        await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_remote_type_detects_remote_keyword():
    response = dict(ADZUNA_RESPONSE_FULL)
    response["results"] = [{**ADZUNA_RESPONSE_FULL["results"][0], "description": "Fully remote role, work from anywhere."}]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "remote"


@pytest.mark.asyncio
async def test_remote_type_detects_hybrid_keyword():
    response = dict(ADZUNA_RESPONSE_FULL)
    response["results"] = [{**ADZUNA_RESPONSE_FULL["results"][0], "description": "Hybrid working, 3 days in office."}]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "hybrid"


@pytest.mark.asyncio
async def test_remote_type_defaults_to_on_site():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ADZUNA_RESPONSE_FULL)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(), http_client=client)
    await client.aclose()
    assert result.jobs[0].remote_type == "on_site"


@pytest.mark.asyncio
async def test_search_tolerates_company_as_wrong_type():
    # `company` is OPTIONAL on NormalizedJob's construction path — a safe
    # "" default exists via _display_name — so a malformed individual field
    # (a string instead of a {"display_name": ...} object) is tolerated,
    # not raised.
    response = {
        "count": 1,
        "results": [{**ADZUNA_RESPONSE_FULL["results"][0], "company": "Acme Corp"}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert result.jobs[0].company == ""


@pytest.mark.asyncio
async def test_search_tolerates_location_as_wrong_type():
    # Same reasoning as company: `location` is OPTIONAL via _display_name's
    # "" fallback, so a list in place of a display_name object is tolerated.
    response = {
        "count": 1,
        "results": [{**ADZUNA_RESPONSE_FULL["results"][0], "location": ["London", "UK"]}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert result.jobs[0].location == ""


@pytest.mark.asyncio
async def test_search_raises_job_provider_error_on_title_wrong_type():
    # `title` is a REQUIRED str field on NormalizedJob with no safe default
    # to fall back to, so pydantic.ValidationError during NormalizedJob(...)
    # construction must surface as JobProviderError, not escape raw.
    response = {
        "count": 1,
        "results": [{**ADZUNA_RESPONSE_FULL["results"][0], "title": 12345}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    with pytest.raises(JobProviderError, match="normalized"):
        await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_search_falls_back_to_len_jobs_when_count_is_non_numeric():
    response = {
        "count": "many",
        "results": [ADZUNA_RESPONSE_FULL["results"][0]],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response)

    provider = AdzunaProvider(app_id="id", app_key="key")
    client = _client(handler)
    result = await provider.search(JobSearchParams(country="gb"), http_client=client)
    await client.aclose()

    assert result.total_results == 1
    assert len(result.jobs) == 1


def test_get_job_provider_returns_singleton_adzuna_provider(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module

    monkeypatch.setattr(job_provider_module, "_provider", None)
    first = get_job_provider(db=db_session)
    second = get_job_provider(db=db_session)
    assert first is second
    assert isinstance(first, AdzunaProvider)


def test_get_job_provider_raises_when_disabled(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module

    monkeypatch.setattr(job_provider_module, "_provider", None)
    row = get_or_create(db_session, "adzuna", "job")
    row.enabled = False
    db_session.commit()
    with pytest.raises(ProviderDisabledError):
        get_job_provider(db=db_session)


def test_get_job_provider_returns_provider_when_enabled(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module

    monkeypatch.setattr(job_provider_module, "_provider", None)
    get_or_create(db_session, "adzuna", "job")
    db_session.commit()
    provider = get_job_provider(db=db_session)
    assert provider is not None


def test_get_job_provider_returns_fake_when_e2e_fake_providers_enabled(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module
    from app.core.fake_providers import FakeJobProvider

    # Patches the `settings` object THIS module actually reads (its own
    # `from app.config import settings` binding), not app.config.settings
    # freshly re-imported -- test_config.py's test_jwt_secret_too_short_raises
    # does importlib.reload(app.config), which replaces app.config.settings
    # with a new instance that every already-imported module's own binding
    # (captured at collection time, before any test runs) doesn't follow.
    monkeypatch.setattr(job_provider_module.settings, "E2E_FAKE_PROVIDERS", True)
    provider = get_job_provider(db=db_session)
    assert isinstance(provider, FakeJobProvider)


def test_get_job_provider_returns_demo_when_job_provider_is_demo(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module
    from app.core.demo_providers import DemoJobProvider

    monkeypatch.setattr(job_provider_module.settings, "JOB_PROVIDER", "demo")
    provider = get_job_provider(db=db_session)
    assert isinstance(provider, DemoJobProvider)


def test_get_job_provider_demo_mode_ignores_disabled_adzuna_toggle(monkeypatch, db_session):
    """Demo mode is a distinct provider identity from "adzuna" -- an admin
    disabling the real adzuna provider must not block demo mode too."""
    import app.core.job_provider as job_provider_module
    from app.core.demo_providers import DemoJobProvider
    from app.core.provider_settings import get_or_create

    row = get_or_create(db_session, "adzuna", "job")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(job_provider_module.settings, "JOB_PROVIDER", "demo")
    provider = get_job_provider(db=db_session)
    assert isinstance(provider, DemoJobProvider)


def test_get_job_provider_raises_when_demo_jobs_disabled(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module

    row = get_or_create(db_session, "demo-jobs", "job")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(job_provider_module.settings, "JOB_PROVIDER", "demo")
    with pytest.raises(ProviderDisabledError):
        get_job_provider(db=db_session)


def test_get_job_provider_treats_missing_row_as_enabled(monkeypatch, db_session):
    import app.core.job_provider as job_provider_module

    # No provider_settings row at all -- get_or_create inside get_job_provider
    # creates one with enabled=True as a side effect, so this must not raise.
    monkeypatch.setattr(job_provider_module, "_provider", None)
    provider = get_job_provider(db=db_session)
    assert provider is not None
