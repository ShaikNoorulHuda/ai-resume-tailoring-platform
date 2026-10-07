import uuid
from io import BytesIO

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fpdf import FPDF
from slowapi.errors import RateLimitExceeded

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


def _make_test_pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text=text)
    return bytes(pdf.output())


def _make_test_docx_bytes(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.fixture()
def client(db_session, tmp_path):
    user = User(
        id=str(uuid.uuid4()),
        email="resume-upload@example.com",
        password_hash="hashed",
        full_name="Resume Uploader",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    from app.main import rate_limit_exceeded_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user, tmp_path


def test_upload_pdf_returns_structured_profile(client):
    test_client, user, tmp_path = client
    pdf_bytes = _make_test_pdf_bytes("Jane Doe")
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["file_type"] == "pdf"
    assert body["structured_profile"] is not None
    assert body["field_provenance"] is not None


def test_upload_docx_returns_structured_profile(client):
    test_client, user, tmp_path = client
    docx_bytes = _make_test_docx_bytes("Jane Doe\nSKILLS\nPython, SQL")
    resp = test_client.post(
        "/api/resume/upload",
        files={
            "file": (
                "resume.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["file_type"] == "docx"


def test_upload_docx_reads_each_paragraph_as_one_bullet(client):
    test_client, user, tmp_path = client
    document = Document()
    for line in ["Jane Doe", "EXPERIENCE", "Data Engineer - Acme | 2020 - 2024", "Built Airflow pipelines", "Led the dbt migration"]:
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    resp = test_client.post(
        "/api/resume/upload",
        files={
            "file": (
                "resume.docx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=CSRF,
    )
    assert resp.status_code == 200
    (job,) = resp.json()["data"]["structured_profile"]["experience"]
    assert job["description"] == "• Built Airflow pipelines\n• Led the dbt migration"


def test_upload_txt_returns_structured_profile(client):
    test_client, user, tmp_path = client
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"Jane Doe\nSKILLS\nPython", "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["file_type"] == "txt"


def test_upload_requires_auth(client):
    test_client, user, tmp_path = client
    test_client.cookies.clear()
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"content", "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 401


def test_upload_requires_csrf(client):
    test_client, user, tmp_path = client
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"content", "text/plain")},
    )
    assert resp.status_code == 403


def test_upload_rejects_oversized_file(client):
    test_client, user, tmp_path = client
    oversized = b"x" * (5 * 1024 * 1024 + 1)
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", oversized, "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 400


def test_reupload_deletes_previous_stored_file(client):
    test_client, user, tmp_path = client
    first = test_client.post(
        "/api/resume/upload",
        files={"file": ("first.txt", b"First resume content", "text/plain")},
        headers=CSRF,
    )
    assert first.status_code == 200
    stored_files_after_first = list(tmp_path.iterdir())
    assert len(stored_files_after_first) == 1

    second = test_client.post(
        "/api/resume/upload",
        files={"file": ("second.txt", b"Second resume content", "text/plain")},
        headers=CSRF,
    )
    assert second.status_code == 200
    stored_files_after_second = list(tmp_path.iterdir())
    assert len(stored_files_after_second) == 1
    assert stored_files_after_second[0] != stored_files_after_first[0]


def test_upload_handles_parser_crash_without_500(client, monkeypatch):
    """`validate_upload` only confirms a PDF is *structurally* parseable
    (PdfReader() succeeds and reports a page count) — it never calls
    `page.extract_text()`, which is a separate parsing step that can still
    raise on a page whose content stream is corrupt even though the PDF's
    xref/page-tree structure is fine. That real gap is simulated here by
    forcing `extract_text` to blow up on an otherwise-valid upload, since
    fabricating actual bytes that pass PdfReader() but fail
    page.extract_text() isn't reliably reproducible by hand. The route must
    turn that into a clean 4xx, not an unhandled exception / raw 500 — and
    it must not touch storage or the DB before doing so.
    """
    test_client, user, tmp_path = client

    import app.api.resume as resume_module

    def _boom(content, file_type):
        raise ValueError("simulated corrupt content stream")

    monkeypatch.setattr(resume_module, "extract_text", _boom)

    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.pdf", _make_test_pdf_bytes("Jane Doe"), "application/pdf")},
        headers=CSRF,
    )

    assert resp.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_upload_rate_limited_after_ten_attempts(client):
    # upload_resume is rate-limited at 10/minute (not 5/minute like the auth
    # routes) — a successful upload doesn't prevent the next call from still
    # counting toward the limit, so 10 valid uploads followed by an 11th is
    # the repeatable way to trigger it.
    test_client, user, tmp_path = client
    for _ in range(10):
        test_client.post(
            "/api/resume/upload",
            files={"file": ("resume.txt", b"Jane Doe\nSKILLS\nPython", "text/plain")},
            headers=CSRF,
        )
    eleventh = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"Jane Doe\nSKILLS\nPython", "text/plain")},
        headers=CSRF,
    )
    assert eleventh.status_code == 429
    body = eleventh.json()
    assert body["data"] is None
    assert "message" in body["error"]
