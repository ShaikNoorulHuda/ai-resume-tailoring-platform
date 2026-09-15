import io
import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api.job_imports import router as job_imports_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.import_batch import ImportBatch
from app.models.user import User, UserRole

CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


def _xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SAMPLE = _xlsx_bytes([
    ["Company", "Job Role", "Full Job Description"],
    ["Company A", "AI Engineer", "Build AI systems."],
])


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="route@example.com", password_hash="x", full_name="R", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    app.dependency_overrides[get_db] = lambda: db_session
    from app.main import http_exception_handler
    from fastapi import HTTPException
    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, db_session


def test_preview_route_returns_mapping_without_persisting(app_client):
    client, user, db_session = app_client
    resp = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["mapping"]["title"] == "Job Role"
    assert body["total_rows"] == 1
    assert db_session.query(Job).count() == 0


def test_confirm_route_persists_and_returns_batch(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]

    resp = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["valid_rows"] == 1
    assert body["status"] == "done"
    assert db_session.query(ImportBatch).count() == 1


def test_list_imports_route_reports_done_status_after_confirm(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]
    client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    )

    resp = client.get("/api/jobs/imports")
    assert resp.status_code == 200
    batches = resp.json()["data"]
    assert len(batches) == 1
    assert batches[0]["status"] == "done"


def test_get_import_route_reports_done_status_after_confirm(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]
    confirm_body = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
        headers=CSRF_HEADERS,
    ).json()["data"]

    resp = client.get(f"/api/jobs/imports/{confirm_body['id']}")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "done"


def test_confirm_route_requires_csrf_header(app_client):
    client, user, db_session = app_client
    preview = client.post(
        "/api/jobs/import",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["data"]

    resp = client.post(
        "/api/jobs/import/confirm",
        files={"file": ("jobs.xlsx", SAMPLE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mapping": json.dumps(preview["mapping"])},
    )
    assert resp.status_code == 403


def test_preview_rejects_unsupported_extension(app_client):
    client, user, db_session = app_client
    resp = client.post("/api/jobs/import", files={"file": ("jobs.txt", b"hi", "text/plain")})
    assert resp.status_code == 400


def test_confirm_requires_authentication():
    from fastapi import FastAPI as _FastAPI
    app = _FastAPI()
    app.include_router(job_imports_router, prefix="/api/jobs")
    client = TestClient(app)
    resp = client.post("/api/jobs/import", files={"file": ("jobs.xlsx", SAMPLE, "application/octet-stream")})
    assert resp.status_code == 401
