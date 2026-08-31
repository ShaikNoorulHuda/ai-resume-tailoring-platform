from io import BytesIO

from docx import Document
from fpdf import FPDF

from app.services.resume_parser.extract_text import (
    extract_text,
    extract_text_from_docx,
    extract_text_from_pdf,
    extract_text_from_txt,
)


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


def test_extract_text_from_pdf_returns_the_written_text():
    content = _make_test_pdf_bytes("Jane Doe Software Engineer")
    result = extract_text_from_pdf(content)
    assert "Jane Doe" in result


def test_extract_text_from_docx_returns_the_written_text():
    content = _make_test_docx_bytes("Jane Doe Software Engineer")
    result = extract_text_from_docx(content)
    assert "Jane Doe Software Engineer" in result


def test_extract_text_from_txt_decodes_utf8():
    content = "Jane Doe — Software Engineer".encode("utf-8")
    result = extract_text_from_txt(content)
    assert "Jane Doe" in result


def test_extract_text_dispatches_on_file_type():
    pdf_content = _make_test_pdf_bytes("Dispatch Test")
    assert "Dispatch Test" in extract_text(pdf_content, "pdf")

    docx_content = _make_test_docx_bytes("Dispatch Test")
    assert "Dispatch Test" in extract_text(docx_content, "docx")

    txt_content = b"Dispatch Test"
    assert "Dispatch Test" in extract_text(txt_content, "txt")


def test_extract_text_raises_on_unsupported_type():
    import pytest

    with pytest.raises(ValueError):
        extract_text(b"whatever", "png")
