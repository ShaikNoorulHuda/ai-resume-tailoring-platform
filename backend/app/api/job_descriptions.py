from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.url_fetch import UrlFetchError, fetch_and_extract_text
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User
from app.schemas.job_description import JobDescriptionCreate

router = APIRouter()

MAX_RAW_TEXT_LENGTH = 50_000
DEFAULT_TITLE_LENGTH = 60


def _summarize(jd: JobDescription) -> dict:
    return {
        "id": jd.id,
        "title": jd.title,
        "source": jd.source,
        "created_at": jd.created_at.isoformat(),
    }


def _serialize(jd: JobDescription) -> dict:
    return {**_summarize(jd), "source_url": jd.source_url, "raw_text": jd.raw_text}


@router.post("", dependencies=[Depends(require_csrf_header)], status_code=status.HTTP_201_CREATED)
async def create_job_description(
    payload: JobDescriptionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.url:
        try:
            raw_text, page_title = await fetch_and_extract_text(payload.url)
        except UrlFetchError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        source = "url"
        source_url = payload.url
        default_title = page_title or payload.url
    else:
        raw_text = payload.text
        source = "pasted"
        source_url = None
        default_title = raw_text[:DEFAULT_TITLE_LENGTH]

    if len(raw_text) > MAX_RAW_TEXT_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job description exceeds the {MAX_RAW_TEXT_LENGTH:,}-character limit",
        )
    if not raw_text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No text could be extracted")

    title = (payload.title or default_title).strip()[:255] or "Untitled"

    jd = JobDescription(
        user_id=current_user.id,
        title=title,
        source=source,
        source_url=source_url,
        raw_text=raw_text,
    )
    db.add(jd)
    db.commit()
    db.refresh(jd)
    return {"data": _serialize(jd), "error": None}
