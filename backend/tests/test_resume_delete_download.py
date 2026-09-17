import os
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session, tmp_path):
    user_a = User(
        id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER
    )
    user_b = User(
        id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER
    )
    db_session.add_all([user_a, user_b])
    db_session.commit()

    stored_path = os.path.join(str(tmp_path), "a-stored.txt")
    with open(stored_path, "wb") as f:
        f.write(b"A's resume file content")

    resume_a = Resume(
        user_id=user_a.id,
        original_filename="a_resume.txt",
        storage_path="a-stored.txt",
        file_type="txt",
        file_size_bytes=24,
        structured_profile={"summary": "A's summary"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume_a)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    return client, user_a, user_b, tmp_path


def test_delete_removes_row_and_file(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete("/api/resume", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True
    assert not os.path.exists(os.path.join(str(tmp_path), "a-stored.txt"))

    get_resp = client.get("/api/resume")
    assert get_resp.json()["data"] is None


def test_delete_requires_csrf(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete("/api/resume")
    assert resp.status_code == 403


def test_delete_404s_when_no_resume(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.delete("/api/resume", headers=CSRF)
    assert resp.status_code == 404


def test_download_returns_original_file_content(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/resume/download")
    assert resp.status_code == 200
    assert resp.content == b"A's resume file content"
    assert resp.headers["content-type"].startswith("text/plain")
    assert "a_resume.txt" in resp.headers["content-disposition"]


def test_download_404s_for_user_with_no_resume(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume/download")
    assert resp.status_code == 404


def test_download_escapes_quotes_in_filename(db_session, tmp_path):
    # original_filename is client-supplied at upload time — a filename
    # containing a double quote must not break out of the
    # Content-Disposition header's filename="..." parameter.
    user = User(
        id=str(uuid.uuid4()), email="quote@example.com", password_hash="x", full_name="Q", role=UserRole.USER
    )
    db_session.add(user)
    db_session.commit()

    stored_path = os.path.join(str(tmp_path), "quote-stored.txt")
    with open(stored_path, "wb") as f:
        f.write(b"content")

    resume = Resume(
        user_id=user.id,
        original_filename='evil".txt',
        storage_path="quote-stored.txt",
        file_type="txt",
        file_size_bytes=7,
    )
    db_session.add(resume)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/resume/download")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"] == 'attachment; filename="evil\\".txt"'


def test_download_handles_non_ascii_filename_without_crashing(db_session, tmp_path):
    """HTTP header values must be latin-1 encodable -- original_filename is
    the client-supplied name from upload time and can contain anything a
    real filesystem allows, including characters outside that range (an
    accented letter, an em dash, a non-Latin script). This previously
    crashed the route with a raw UnicodeEncodeError/500."""
    user = User(
        id=str(uuid.uuid4()), email="unicode@example.com", password_hash="x", full_name="U", role=UserRole.USER
    )
    db_session.add(user)
    db_session.commit()

    stored_path = os.path.join(str(tmp_path), "unicode-stored.txt")
    with open(stored_path, "wb") as f:
        f.write(b"content")

    resume = Resume(
        user_id=user.id,
        original_filename="Résumé — Noor.txt",
        storage_path="unicode-stored.txt",
        file_type="txt",
        file_size_bytes=7,
    )
    db_session.add(resume)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/resume/download")
    assert resp.status_code == 200
    disposition = resp.headers["content-disposition"]
    assert 'filename="Rsum  Noor.txt"' in disposition
    assert "filename*=UTF-8''R%C3%A9sum%C3%A9%20%E2%80%94%20Noor.txt" in disposition
