from io import BytesIO

from docx import Document
from fastapi import HTTPException, status
from pypdf import PdfReader

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5MB

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"


def detect_file_type(content: bytes) -> str | None:
    """Returns "pdf" | "docx" | "txt" based on the actual bytes — never
    the client-supplied filename or MIME type, both fully attacker-
    controlled and never consulted here."""
    if content.startswith(_PDF_MAGIC):
        # The magic prefix alone doesn't guarantee a well-formed PDF —
        # confirm it's actually parseable, symmetric with the DOCX check
        # below. Without this, a "%PDF-"-prefixed but corrupted payload
        # would pass validation here and then crash uncaught later, in
        # extract_text_from_pdf (pypdf.errors.PdfStreamError).
        try:
            reader = PdfReader(BytesIO(content))
            len(reader.pages)
        except Exception:
            return None
        return "pdf"

    if content.startswith(_ZIP_MAGIC):
        # DOCX is OOXML (a zip); the zip magic bytes alone match any zip
        # file, so confirm it's actually readable as a DOCX rather than
        # trusting the magic bytes in isolation.
        try:
            Document(BytesIO(content))
            return "docx"
        except Exception:
            return None

    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if b"\x00" in content:
        return None
    return "txt"


def validate_upload(content: bytes) -> str:
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File exceeds the 5MB size limit")

    file_type = detect_file_type(content)
    if file_type is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type — only PDF, DOCX, and TXT are accepted",
        )
    return file_type
