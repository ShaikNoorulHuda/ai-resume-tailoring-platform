from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.matching import compute_match
from app.core.rate_limit import limiter
from app.core.timeutil import utcnow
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
    return {
        **_summarize(jd),
        "source_url": jd.source_url,
        "raw_text": jd.raw_text,
        "analysis": jd.analysis,
        "analyzed_at": jd.analyzed_at.isoformat() if jd.analyzed_at else None,
    }


@router.post("", dependencies=[Depends(require_csrf_header)], status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def create_job_description(
    request: Request,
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


@router.get("")
def list_job_descriptions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jds = db.scalars(
        select(JobDescription)
        .where(JobDescription.user_id == current_user.id)
        .order_by(JobDescription.created_at.desc())
    ).all()
    return {"data": [_summarize(jd) for jd in jds], "error": None}


@router.get("/{job_description_id}")
def get_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    return {"data": _serialize(jd), "error": None}


@router.delete("/{job_description_id}", dependencies=[Depends(require_csrf_header)])
def delete_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    db.delete(jd)
    db.commit()
    return {"data": {"deleted": True}, "error": None}


@router.post("/{job_description_id}/analyze", dependencies=[Depends(require_csrf_header)])
async def analyze_job_description_route(
    job_description_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")

    if jd.analysis is not None and not force:
        return {"data": jd.analysis, "error": None}

    try:
        analysis = await analyze_job_description(llm, jd.raw_text)
    except JdAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jd.analysis = analysis
    jd.analyzed_at = utcnow()
    db.commit()
    return {"data": analysis, "error": None}


@router.get("/{job_description_id}/match")
def match_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    if jd.analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This job description hasn't been analyzed yet")

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    result = compute_match(resume.structured_profile or {}, jd.analysis)
    return {"data": result, "error": None}
