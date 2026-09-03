from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user
from app.database import get_db
from app.models.resume_version import ResumeVersion
from app.models.user import User

router = APIRouter()


def _summarize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        "id": version.id,
        "job_description_id": version.job_description_id,
        "job_title": job_title,
        "version_number": version.version_number,
        "overall_score": version.match_result.get("overall_score"),
        "ats_score": version.ats_score.get("score"),
        "created_at": version.created_at.isoformat(),
    }


def _serialize_version(version: ResumeVersion, job_title: str) -> dict:
    return {
        **_summarize_version(version, job_title),
        "structured_profile": version.structured_profile,
        "match_result": version.match_result,
        "ats_result": version.ats_score,
    }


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
