from abc import ABC, abstractmethod
from datetime import datetime
import re

from fastapi import Depends
import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.core.provider_settings import active_job_provider_id, require_enabled
from app.database import get_db
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"
REQUEST_TIMEOUT_SECONDS = 10.0

# Adzuna's supported country codes and their job-market currency. Adzuna's
# job payload carries no currency field, so this is the only source of
# truth for NormalizedJob.currency.
_CURRENCY_BY_COUNTRY = {
    "at": "EUR", "au": "AUD", "br": "BRL", "ca": "CAD", "ch": "CHF",
    "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR",
    "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN",
    "sg": "SGD", "us": "USD", "za": "ZAR",
}

SUPPORTED_COUNTRIES = frozenset(_CURRENCY_BY_COUNTRY)

_JOB_TYPE_FLAGS = {"full_time", "part_time", "contract", "permanent"}

_HYBRID_PATTERN = re.compile(r"\bhybrid\b", re.IGNORECASE)
_REMOTE_PATTERN = re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b", re.IGNORECASE)


class JobProviderError(Exception):
    """Raised for any condition that should surface as a clean error to a
    caller — network failure, timeout, non-2xx response, or a response
    that isn't shaped like a job search result. A raw httpx exception
    must never escape this module."""


class JobProvider(ABC):
    @abstractmethod
    async def search(self, params: JobSearchParams) -> JobSearchResult:
        """Returns one page of normalized job results. Raises
        JobProviderError on any failure."""
        raise NotImplementedError


def _remote_type(title: str, description: str) -> str:
    """Best-effort keyword scan — not authoritative. Checked in
    hybrid-before-remote order since "hybrid" is the more specific claim
    when a listing mentions both."""
    text = f"{title} {description}"
    if _HYBRID_PATTERN.search(text):
        return "hybrid"
    if _REMOTE_PATTERN.search(text):
        return "remote"
    return "on_site"


def _employment_type(raw: dict) -> str | None:
    contract_time = raw.get("contract_time")
    contract_type = raw.get("contract_type")
    if contract_time and contract_type:
        return f"{contract_time}_{contract_type}"
    return contract_type or contract_time


def _posted_at(raw: dict) -> datetime | None:
    created = raw.get("created")
    if not created:
        return None
    try:
        return datetime.fromisoformat(created.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def _display_name(value: object) -> str:
    """Adzuna's `company` and `location` are normally `{"display_name":
    ...}` objects, but untrusted JSON can put anything there (a string, a
    list, null). Anything that isn't a dict safely normalizes to ""
    rather than raising AttributeError from a stray `.get()` call."""
    return (value.get("display_name") or "") if isinstance(value, dict) else ""


def _normalize_job(raw: dict, country: str) -> NormalizedJob:
    title = raw.get("title") or ""
    description = raw.get("description") or ""
    return NormalizedJob(
        external_id=str(raw.get("id") or ""),
        title=title,
        company=_display_name(raw.get("company")),
        location=_display_name(raw.get("location")),
        salary_min=raw.get("salary_min"),
        salary_max=raw.get("salary_max"),
        currency=_CURRENCY_BY_COUNTRY.get(country),
        employment_type=_employment_type(raw),
        description=description,
        url=raw.get("redirect_url") or "",
        posted_at=_posted_at(raw),
        remote_type=_remote_type(title, description),
    )


class AdzunaProvider(JobProvider):
    def __init__(self, app_id: str, app_key: str):
        self._app_id = app_id
        self._app_key = app_key

    async def search(
        self, params: JobSearchParams, *, http_client: httpx.AsyncClient | None = None
    ) -> JobSearchResult:
        query: dict[str, str | int] = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "results_per_page": params.results_per_page,
            "content-type": "application/json",
        }
        if params.keywords:
            query["what"] = params.keywords
        if params.location:
            query["where"] = params.location
        if params.salary_min is not None:
            query["salary_min"] = params.salary_min
        if params.salary_max is not None:
            query["salary_max"] = params.salary_max
        if params.posted_within_days is not None:
            query["max_days_old"] = params.posted_within_days
        for job_type in params.job_type or []:
            if job_type in _JOB_TYPE_FLAGS:
                query[job_type] = 1

        url = f"{ADZUNA_BASE_URL}/{params.country}/search/{params.page}"

        client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        owns_client = http_client is None
        try:
            try:
                response = await client.get(url, params=query)
            except httpx.HTTPError as exc:
                raise JobProviderError(f"Adzuna request failed: {exc}") from exc

            if response.status_code >= 400:
                raise JobProviderError(f"Adzuna returned status {response.status_code}")

            try:
                payload = response.json()
            except ValueError as exc:
                raise JobProviderError("Adzuna response was not valid JSON") from exc

            if not isinstance(payload, dict) or "results" not in payload:
                raise JobProviderError("Adzuna response was missing the results field")

            results = payload["results"]
            if not isinstance(results, list):
                raise JobProviderError("Adzuna response's results field was not a list")

            # Everything from here converts untrusted parsed JSON into typed
            # domain objects. Any exception raised during that conversion
            # (pydantic.ValidationError — a ValueError subclass — plus
            # AttributeError/TypeError/KeyError from malformed shapes we
            # haven't anticipated) must become a JobProviderError: it is the
            # only exception type allowed to escape this module.
            try:
                jobs = [
                    _normalize_job(raw, params.country)
                    for raw in results
                    if isinstance(raw, dict)
                ]
                # Adzuna's `count` is the corpus-wide match total used for
                # pagination, not len(jobs) — it can legitimately exceed the
                # number of jobs on this page (or when some entries were
                # filtered out above as malformed). Only fall back to
                # len(jobs) when count is absent or not the int it should be.
                count = payload.get("count")
                total = count if isinstance(count, int) else len(jobs)
                return JobSearchResult(jobs=jobs, total_results=total, page=params.page)
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                raise JobProviderError(f"Adzuna response could not be normalized: {exc}") from exc
        finally:
            if owns_client:
                await client.aclose()


_provider: JobProvider | None = None


def get_job_provider(db: Session = Depends(get_db)) -> JobProvider:
    """FastAPI dependency — routes take `Depends(get_job_provider)` rather
    than constructing a provider directly, same pattern as
    `get_llm_provider`/`get_storage`. Lazily constructs a single
    AdzunaProvider on first use, not at import time, so importing this
    module never requires ADZUNA_APP_ID/ADZUNA_APP_KEY to be set — only
    actually calling the provider does.

    Checks the active provider's provider_settings row (see
    active_job_provider_id) for `enabled` on every call (cheap PK
    lookup, via require_enabled — shared with get_llm_provider, see
    app/core/provider_settings.py) and raises
    provider_settings.ProviderDisabledError when an admin has turned the
    provider off — the singleton itself is unaffected by that flag, only
    whether this function hands it out. ProviderDisabledError is caught by
    a dedicated @app.exception_handler in main.py, NOT by any route's own
    try/except — FastAPI resolves `Depends(get_job_provider)` before a
    route's function body (and its try block) ever runs.

    Adzuna's row.config is never read here: per
    docs/superpowers/specs/2026-09-10-phase5-provider-config-design.md,
    job-provider config has no schema (§31 lists only enable/disable/test
    for job providers) -- `enabled` is the only knob this function checks,
    deliberately, not an oversight.

    E2E_FAKE_PROVIDERS (off by default, see app/config.py) short-circuits
    to app/core/fake_providers.FakeJobProvider before any of the above --
    real E2E (Playwright, a separate uvicorn process) can't use FastAPI's
    dependency_overrides the way the pytest suite's own fakes do.

    JOB_PROVIDER=="demo" selects app/core/demo_providers.DemoJobProvider,
    gated by its own "demo-jobs" row -- a distinct identity from "adzuna",
    so disabling one never blocks the other. Rows self-heal as enabled, so
    demo mode still works on a fresh deployment with no provider_settings
    rows populated at all."""
    if settings.E2E_FAKE_PROVIDERS:
        from app.core.fake_providers import FakeJobProvider

        return FakeJobProvider()
    provider_id = active_job_provider_id()
    require_enabled(db, provider_id, "job", "Job search is currently disabled by an administrator")
    if provider_id == "demo-jobs":
        from app.core.demo_providers import DemoJobProvider

        return DemoJobProvider()
    global _provider
    if _provider is None:
        _provider = AdzunaProvider(app_id=settings.ADZUNA_APP_ID or "", app_key=settings.ADZUNA_APP_KEY or "")
    return _provider
