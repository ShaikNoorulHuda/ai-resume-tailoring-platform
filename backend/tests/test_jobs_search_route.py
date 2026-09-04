import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.jobs import router as jobs_router
from app.core.job_provider import JobProvider, JobProviderError, get_job_provider
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.user import User, UserRole
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


def _normalized(external_id="1", title="Engineer"):
    return NormalizedJob(
        external_id=external_id, source="adzuna", title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
    )


class FakeJobProvider(JobProvider):
    def __init__(self):
        self.result = JobSearchResult(jobs=[_normalized()], total_results=1, page=1)
        self.error: Exception | None = None
        self.received_params: JobSearchParams | None = None

    async def search(self, params: JobSearchParams) -> JobSearchResult:
        self.received_params = params
        if self.error:
            raise self.error
        return self.result


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="jobs@example.com", password_hash="x", full_name="Jobs", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    fake_provider = FakeJobProvider()

    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_job_provider] = lambda: fake_provider
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    return client, user, fake_provider, db_session


def test_search_persists_and_returns_jobs(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"keywords": "data scientist"})
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["total_results"] == 1
    assert body["page"] == 1
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["title"] == "Engineer"
    assert body["jobs"][0]["id"]
    assert db_session.query(Job).count() == 1
    assert fake_provider.received_params.keywords == "data scientist"


def test_search_rejects_unsupported_country_without_calling_provider(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"country": "xx"})
    assert resp.status_code == 400
    assert fake_provider.received_params is None
    assert db_session.query(Job).count() == 0


def test_search_returns_502_on_provider_error(app_client):
    client, user, fake_provider, db_session = app_client
    fake_provider.error = JobProviderError("Adzuna returned status 401")
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 502


def test_search_repeated_query_upserts_not_duplicates(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search")
    client.get("/api/jobs/search")
    assert db_session.query(Job).count() == 1


def test_search_requires_authentication(app_client):
    client, user, fake_provider, db_session = app_client
    resp = client.get("/api/jobs/search")
    assert resp.status_code == 401


def test_search_maps_repeated_job_type_query_param(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    client.get("/api/jobs/search", params=[("job_type", "full_time"), ("job_type", "contract")])
    assert fake_provider.received_params.job_type == ["full_time", "contract"]


def test_search_rejects_results_per_page_over_50(app_client):
    client, user, fake_provider, db_session = app_client
    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.get("/api/jobs/search", params={"results_per_page": 100})
    assert resp.status_code == 422
