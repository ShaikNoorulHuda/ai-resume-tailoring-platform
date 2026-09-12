import logging

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ats_score import compute_ats_score
from app.core.deps import get_current_user, require_csrf_header
from app.core.file_validation import validate_upload
from app.core.rate_limit import limiter
from app.core.storage import StorageProvider, get_storage
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User
from app.schemas.resume import ResumeUpdate
from app.services.resume_parser.extract_text import extract_text
from app.services.resume_parser.structure import structure_resume

logger = logging.getLogger(__name__)

router = APIRouter()

# Column is String(255) in app.models.resume.Resume.original_filename — this
# leaves headroom for the "attachment; filename=..." escaping in
# download_resume while keeping the value well under the column's cap, and
# bounds how much of a client-supplied filename we'll ever store or log.
MAX_FILENAME_LENGTH = 200


def _serialize(resume: Resume) -> dict:
    return {
        "original_filename": resume.original_filename,
        "file_type": resume.file_type,
        "file_size_bytes": resume.file_size_bytes,
        "structured_profile": resume.structured_profile,
        "field_provenance": resume.field_provenance,
        "uploaded_at": resume.uploaded_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
    }


@router.post("/upload", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    content = await file.read()
    file_type = validate_upload(content)

    # `validate_upload` only confirms the file is structurally well-formed
    # enough to be *recognized* as a pdf/docx/txt (e.g. for PDF it checks
    # PdfReader() can open it and report a page count) — it does not
    # guarantee that every subsequent parsing step will succeed. A page
    # with a corrupt content stream, for example, can still blow up inside
    # `page.extract_text()` even though the PDF's structure looked fine.
    # Without this guard that would surface as an unhandled 500 instead of
    # a clean, actionable error — and it must fail before any storage.save
    # or DB write so a bad upload never overwrites a user's existing resume.
    try:
        raw_text = extract_text(content, file_type)
        structured_profile, field_provenance = structure_resume(raw_text)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning(
            "Resume parsing failed for user %s (file_type=%s): %s",
            current_user.id,
            file_type,
            exc,
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not read this file — it may be corrupted or not a valid resume document",
        )

    original_filename = (file.filename or f"resume.{file_type}")[:MAX_FILENAME_LENGTH]
    storage_path = storage.save(content, file_type)

    existing = db.scalar(select(Resume).where(Resume.user_id == current_user.id))
    old_storage_path = existing.storage_path if existing else None
    if existing:
        existing.original_filename = original_filename
        existing.storage_path = storage_path
        existing.file_type = file_type
        existing.file_size_bytes = len(content)
        existing.raw_text = raw_text
        existing.structured_profile = structured_profile
        existing.field_provenance = field_provenance
        existing.updated_at = utcnow()
        resume = existing
    else:
        resume = Resume(
            user_id=current_user.id,
            original_filename=original_filename,
            storage_path=storage_path,
            file_type=file_type,
            file_size_bytes=len(content),
            raw_text=raw_text,
            structured_profile=structured_profile,
            field_provenance=field_provenance,
        )
        db.add(resume)

    db.commit()
    db.refresh(resume)
    if old_storage_path:
        storage.delete(old_storage_path)
    return {"data": _serialize(resume), "error": None}


@router.get("")
def get_resume(current_user: User = Depends(get_current_user)):
    resume = current_user.resume
    if resume is None:
        return {"data": None, "error": None}
    return {"data": _serialize(resume), "error": None}


@router.put("", dependencies=[Depends(require_csrf_header)])
def update_resume(
    payload: ResumeUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    resume.structured_profile = payload.structured_profile.model_dump()
    resume.field_provenance = None
    resume.updated_at = utcnow()
    db.commit()
    db.refresh(resume)
    return {"data": _serialize(resume), "error": None}


_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}


@router.delete("", dependencies=[Depends(require_csrf_header)])
def delete_resume(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    storage_path = resume.storage_path
    db.delete(resume)
    db.commit()
    storage.delete(storage_path)
    return {"data": {"deleted": True}, "error": None}


@router.get("/download")
def download_resume(
    current_user: User = Depends(get_current_user),
    storage: StorageProvider = Depends(get_storage),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    try:
        content = storage.read(resume.storage_path)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The stored resume file is no longer available — try re-uploading",
        )
    # original_filename is the client-supplied name from upload time — never
    # trusted verbatim in a header value, same principle as the magic-byte
    # content sniffing in file_validation.py. Escaping backslash and double
    # quote (RFC 2616 quoted-string rules) prevents a crafted filename from
    # breaking out of the filename="..." parameter.
    safe_filename = resume.original_filename.replace("\\", "\\\\").replace('"', '\\"')
    return Response(
        content=content,
        media_type=_CONTENT_TYPES.get(resume.file_type, "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )


@router.get("/ats-score")
def get_resume_ats_score(current_user: User = Depends(get_current_user)):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")
    return {"data": compute_ats_score(resume.structured_profile or {}), "error": None}
