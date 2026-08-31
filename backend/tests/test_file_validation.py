from io import BytesIO

import pytest
from docx import Document
from fastapi import HTTPException
from fpdf import FPDF

from app.core.file_validation import MAX_FILE_SIZE_BYTES, detect_file_type, validate_upload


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


def test_detect_file_type_recognizes_pdf():
    assert detect_file_type(_make_test_pdf_bytes("Resume")) == "pdf"


def test_detect_file_type_recognizes_docx():
    assert detect_file_type(_make_test_docx_bytes("Resume")) == "docx"


def test_detect_file_type_recognizes_txt():
    assert detect_file_type(b"Plain text resume content") == "txt"


def test_detect_file_type_returns_none_for_corrupted_zip():
    # Zip magic bytes but not a real docx/zip structure underneath.
    assert detect_file_type(b"PK\x03\x04garbage-not-a-real-zip") is None


def test_detect_file_type_returns_none_for_corrupted_pdf():
    # "%PDF-" magic prefix but not a real PDF structure underneath —
    # symmetric with the corrupted-zip case above. Without structural
    # validation, this would pass detection here and only fail later,
    # uncaught, inside extract_text_from_pdf.
    assert detect_file_type(b"%PDF-1.4 garbage-not-a-real-pdf-structure") is None


def test_detect_file_type_returns_none_for_binary_garbage():
    assert detect_file_type(bytes(range(256))) is None


def test_validate_upload_accepts_valid_pdf():
    file_type = validate_upload(_make_test_pdf_bytes("Resume"))
    assert file_type == "pdf"


def test_validate_upload_rejects_oversized_file():
    oversized = b"x" * (MAX_FILE_SIZE_BYTES + 1)
    with pytest.raises(HTTPException) as exc_info:
        validate_upload(oversized)
    assert exc_info.value.status_code == 400


def test_validate_upload_rejects_unrecognized_content():
    with pytest.raises(HTTPException) as exc_info:
        validate_upload(bytes(range(256)))
    assert exc_info.value.status_code == 400


def test_validate_upload_ignores_filename_and_checks_content_only():
    # A .pdf-named file whose actual bytes are plain text must be
    # classified by content (txt), not by the filename's claimed type —
    # this is the core security property: validate_upload takes no
    # filename argument at all, so there's nothing to spoof.
    file_type = validate_upload(b"just plain text, not a real pdf")
    assert file_type == "txt"
