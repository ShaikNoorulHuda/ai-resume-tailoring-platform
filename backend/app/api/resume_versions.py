from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user, require_csrf_header
from app.core.storage import StorageProvider, get_storage
from app.core.version_serializers import _serialize_version, _summarize_version
from app.database import get_db
from app.models.resume_version import ResumeVersion
from app.models.user import User

router = APIRouter()


def _get_owned_version(db: Session, version_id: str, user: User) -> ResumeVersion:
    version = db.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.user_id == user.id)
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume version not found")
    return version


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
    return {"data": _serialize_version(version, version.job_description.title), "error": None}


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
    # Same escaping principle as resume.py's download_resume — a JD title is
    # user-supplied and never trusted verbatim in a header value.
    safe_filename = raw_filename.replace("\\", "\\\\").replace('"', '\\"')
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )
