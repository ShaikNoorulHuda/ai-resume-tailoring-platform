from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy import null as sql_null
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.ats_score import compute_ats_score
from app.core.content_disposition import content_disposition_attachment, content_disposition_inline
from app.core.deps import get_current_user, require_csrf_header
from app.core.matching import compute_match
from app.core.rate_limit import limiter
from app.core.storage import StorageProvider, get_storage
from app.core.timeutil import utcnow
from app.core.version_edits import unbacked_terms
from app.core.version_serializers import _serialize_version, _summarize_version
from app.database import get_db
from app.models.resume_version import ResumeVersion
from app.models.user import User
from app.pdf.original_style import TAILORED_MIN_BODY_SIZE, TEMPLATES, USER_EDIT_MIN_BODY_SIZE
from app.schemas.resume import TailoredProfileUpdate

router = APIRouter()


def _get_owned_version(db: Session, version_id: str, user: User) -> ResumeVersion:
    version = db.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.user_id == user.id)
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume version not found")
    return version


def _warnings(version: ResumeVersion, user: User) -> list[dict]:
    if version.generated_profile is None:
        return []
    base = user.resume.structured_profile if user.resume else None
    return unbacked_terms(version.structured_profile, base, version.job_description.analysis)


def _apply_profile(
    version: ResumeVersion, profile: dict, storage: StorageProvider, db: Session, *, min_body_size: float
) -> None:
    """Render first, then update the row, commit, and only then delete the
    old PDF — a failed render leaves the version exactly as it was.
    `min_body_size`: USER_EDIT_MIN_BODY_SIZE for a user's edit (rendered
    as-is), TAILORED_MIN_BODY_SIZE for the generated profile."""
    highlight = (version.tailoring_report or {}).get("evidenced_terms") or []
    pdf, pages = TEMPLATES["original_style"].render_with_pages(
        profile, highlight_terms=highlight, min_body_size=min_body_size
    )
    new_path = storage.save(pdf, "pdf")
    old_path = version.pdf_storage_path
    version.structured_profile = profile
    version.ats_score = compute_ats_score(profile)
    analysis = version.job_description.analysis
    if analysis:
        version.match_result = compute_match(profile, analysis)
    version.page_count = pages
    version.pdf_storage_path = new_path
    try:
        db.commit()
    except Exception:
        # The row still points at the old PDF; don't leave the new one orphaned.
        db.rollback()
        storage.delete(new_path)
        raise
    db.refresh(version)
    storage.delete(old_path)


@router.get("")
def list_resume_versions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    versions = db.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.user_id == current_user.id)
        .options(joinedload(ResumeVersion.job_description))
        .order_by(ResumeVersion.created_at.desc())
    ).all()
    return {"data": [_summarize_version(v, v.job_description.title) for v in versions], "error": None}


# NOTE: this route MUST be declared before GET /{version_id} below — FastAPI
# matches routes in declaration order, and /{version_id} is a catch-all path
# param that would otherwise swallow "/compare" as version_id="compare".
@router.get("/compare")
def compare_resume_versions(
    a: str,
    b: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    version_a = _get_owned_version(db, a, current_user)
    version_b = _get_owned_version(db, b, current_user)
    return {
        "data": {
            "a": _serialize_version(version_a, version_a.job_description.title),
            "b": _serialize_version(version_b, version_b.job_description.title),
        },
        "error": None,
    }


@router.get("/{version_id}")
def get_resume_version(
    version_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    version = _get_owned_version(db, version_id, current_user)
    return {
        "data": {**_serialize_version(version, version.job_description.title), "warnings": _warnings(version, current_user)},
        "error": None,
    }


@router.put("/{version_id}", dependencies=[Depends(require_csrf_header)])
@limiter.limit("30/minute")
def update_resume_version(
    request: Request,
    version_id: str,
    payload: TailoredProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    if version.generated_profile is None:
        version.generated_profile = version.structured_profile
    version.edited_at = utcnow()
    _apply_profile(version, payload.structured_profile.model_dump(), storage, db, min_body_size=USER_EDIT_MIN_BODY_SIZE)
    return {
        "data": {**_serialize_version(version, version.job_description.title), "warnings": _warnings(version, current_user)},
        "error": None,
    }


@router.post("/{version_id}/reset", dependencies=[Depends(require_csrf_header)])
@limiter.limit("30/minute")
def reset_resume_version(
    request: Request,
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    if version.generated_profile is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This version has no edits to reset")
    generated = version.generated_profile
    # SQL NULL, not the JSON 'null' a plain None writes to a JSON column.
    version.generated_profile = sql_null()
    version.edited_at = None
    _apply_profile(version, generated, storage, db, min_body_size=TAILORED_MIN_BODY_SIZE)
    return {"data": {**_serialize_version(version, version.job_description.title), "warnings": []}, "error": None}


@router.delete("/{version_id}", dependencies=[Depends(require_csrf_header)])
def delete_resume_version(
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    pdf_storage_path = version.pdf_storage_path
    db.delete(version)
    db.commit()
    storage.delete(pdf_storage_path)
    return {"data": {"deleted": True}, "error": None}


@router.get("/{version_id}/pdf")
def download_resume_version_pdf(
    version_id: str,
    inline: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    try:
        content = storage.read(version.pdf_storage_path)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The stored PDF is no longer available — try regenerating this version",
        )

    job_title = version.job_description.title
    raw_filename = f"{job_title}_v{version.version_number}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": (content_disposition_inline if inline else content_disposition_attachment)(raw_filename)},
    )
