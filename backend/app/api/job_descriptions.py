import asyncio
import copy
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ats_score import compute_ats_score
from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.matching import compute_match
from app.core.provider_settings import active_llm_provider_id
from app.core.rate_limit import limiter
from app.core.selection import fit_to_two_pages
from app.core.storage import StorageProvider, get_storage
from app.core.tailoring import TailoringError, generate_tailored_profile
from app.core.timeutil import utcnow
from app.core.url_fetch import UrlFetchError, fetch_and_extract_text
from app.core.usage_tracking import record_event
from app.core.version_serializers import _serialize_version, _summarize_version
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume_version import ResumeVersion
from app.models.user import User
from app.pdf.classic_ats import TEMPLATES as CLASSIC_TEMPLATES
from app.pdf.original_style import TAILORED_MIN_BODY_SIZE
from app.pdf.original_style import TEMPLATES as ORIGINAL_STYLE_TEMPLATES
from app.schemas.job_description import JobDescriptionCreate

router = APIRouter()

logger = logging.getLogger(__name__)

TEMPLATES = {**CLASSIC_TEMPLATES, **ORIGINAL_STYLE_TEMPLATES}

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


def _get_owned_jd(db: Session, job_description_id: str, user: User) -> JobDescription:
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    return jd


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

    # find-or-create bridge: when this create call is tagged with the Job it
    # came from (bulk_tailor.py's _bridge_job_description, or a future
    # native-job "Tailor Resume" click), a repeat call for the same
    # (job_id, user) must return the existing row instead of spawning a
    # duplicate JobDescription -- this is the sole idempotency guard for
    # that path, so it must run before the JobDescription(...) construction
    # below, not after.
    if payload.job_id:
        existing = db.scalar(
            select(JobDescription).where(
                JobDescription.job_id == payload.job_id, JobDescription.user_id == current_user.id
            )
        )
        if existing is not None:
            return {"data": _serialize(existing), "error": None}

    jd = JobDescription(
        user_id=current_user.id,
        title=title,
        source=source,
        source_url=source_url,
        raw_text=raw_text,
        job_id=payload.job_id,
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
    jd = _get_owned_jd(db, job_description_id, current_user)
    return {"data": _serialize(jd), "error": None}


@router.delete("/{job_description_id}", dependencies=[Depends(require_csrf_header)])
def delete_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    pdf_paths = [v.pdf_storage_path for v in jd.resume_versions]
    db.delete(jd)
    db.commit()
    for path in pdf_paths:
        storage.delete(path)
    return {"data": {"deleted": True}, "error": None}


@router.post("/{job_description_id}/analyze", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def analyze_job_description_route(
    request: Request,
    job_description_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = _get_owned_jd(db, job_description_id, current_user)

    if jd.analysis is not None and not force:
        return {"data": jd.analysis, "error": None}

    # Resolved lazily, not as an eager `Depends(get_llm_provider)` -- this
    # branch is the only path in this route that actually needs the LLM.
    # An eager Depends() would make get_llm_provider's ProviderDisabledError
    # block every already-analyzed, non-force request too, even though
    # those return above without ever calling the LLM.
    llm: LLMProvider = get_llm_provider(db)
    start = time.monotonic()
    try:
        analysis = await analyze_job_description(llm, jd.raw_text)
    except JdAnalysisError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                success=False, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed JD analysis", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    try:
        record_event(
            db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
            success=True, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": None},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful JD analysis", exc_info=True)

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
    jd = _get_owned_jd(db, job_description_id, current_user)
    if jd.analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This job description hasn't been analyzed yet")

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    result = compute_match(resume.structured_profile or {}, jd.analysis)
    return {"data": result, "error": None}


async def _tailor_for_job_description(
    db: Session, jd: JobDescription, current_user: User, llm: LLMProvider, storage: StorageProvider
) -> dict:
    """The full tailor pipeline (JD analysis if not cached ->
    generate_tailored_profile -> ATS score -> match -> PDF -> ResumeVersion),
    extracted out of tailor_job_description so app/core/bulk_tailor.py (Task
    9) can call the EXACT same code for a bulk-tailor run instead of
    reimplementing any part of it -- this module must never grow a second
    tailoring engine. Raises HTTPException on any failure, same as the route
    did before extraction; bulk_tailor.py catches that per-job."""
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    if jd.analysis is None:
        analyze_start = time.monotonic()
        try:
            analysis = await analyze_job_description(llm, jd.raw_text)
        except JdAnalysisError as exc:
            try:
                record_event(
                    db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                    success=False,
                    meta={"latency_ms": int((time.monotonic() - analyze_start) * 1000), "error": str(exc)[:500]},
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.warning("usage_tracking.record_event failed for a failed JD analysis in tailor", exc_info=True)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                success=True, meta={"latency_ms": int((time.monotonic() - analyze_start) * 1000), "error": None},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a successful JD analysis in tailor", exc_info=True)

        # jd.analysis is assigned only here, after the tracking block above —
        # not immediately on the analyze_job_description() call above — so a
        # tracking-commit failure's db.rollback() (which discards every
        # pending change in the session, not just the tracking row) can never
        # wipe out this analysis result before it's persisted.
        jd.analysis = analysis
        jd.analyzed_at = utcnow()
        db.commit()

    tailor_start = time.monotonic()
    try:
        tailored_profile, tailoring_report = await generate_tailored_profile(
            llm, resume.structured_profile or {}, jd.analysis
        )
    except TailoringError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                success=False, meta={"latency_ms": int((time.monotonic() - tailor_start) * 1000), "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed resume tailoring", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    llm_error = tailoring_report.get("llm_error")
    try:
        record_event(
            db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
            success=llm_error is None,
            meta={"latency_ms": int((time.monotonic() - tailor_start) * 1000), "error": (llm_error or None) and llm_error[:500]},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a resume tailoring", exc_info=True)

    highlight_terms = list(tailoring_report.get("evidenced_terms") or [])
    template = TEMPLATES["original_style"]
    # The page fit lays the PDF out several times (CPU-bound, seconds for a
    # long master resume), so it runs in a worker thread instead of freezing
    # the event loop. Only plain dicts/lists cross over — no session or ORM
    # object is touched inside the thread.
    fit = await asyncio.to_thread(
        fit_to_two_pages,
        copy.deepcopy(tailored_profile),  # may share nested dicts with ORM-loaded JSON
        copy.deepcopy(jd.analysis),
        lambda profile: template.render_with_pages(
            profile, highlight_terms=highlight_terms, min_body_size=TAILORED_MIN_BODY_SIZE
        ),
        measure=lambda profile: template.measure(
            profile, highlight_terms=highlight_terms, min_body_size=TAILORED_MIN_BODY_SIZE
        ),
    )
    tailored_profile = fit.profile
    selection = tailoring_report.setdefault("selection", {"kept": [], "omitted": [], "fit_failed": False})
    selection["omitted"].extend(fit.dropped)
    selection["fit_failed"] = fit.fit_failed

    ats_score = compute_ats_score(tailored_profile)
    match_result = compute_match(tailored_profile, jd.analysis)

    pdf_storage_path = storage.save(fit.pdf, "pdf")

    # Not transactionally atomic against concurrent tailor requests for the
    # same JD (a race could produce a duplicate version_number) — acceptable
    # for this app's scale, same simple-over-locked stance the rest of the
    # codebase takes (e.g. resume upsert has no row lock either).
    # Uses MAX(version_number), not COUNT(*), so numbering stays monotonic
    # even after a version has been deleted (COUNT alone would reuse a
    # version_number that's already been shown to the user / embedded in a
    # downloaded PDF filename).
    highest = db.scalar(
        select(func.max(ResumeVersion.version_number)).where(
            ResumeVersion.job_description_id == jd.id, ResumeVersion.user_id == current_user.id
        )
    ) or 0

    version = ResumeVersion(
        user_id=current_user.id,
        job_description_id=jd.id,
        version_number=highest + 1,
        structured_profile=tailored_profile,
        ats_score=ats_score,
        match_result=match_result,
        tailoring_report=tailoring_report,
        page_count=fit.pages,
        pdf_storage_path=pdf_storage_path,
    )
    db.add(version)
    try:
        db.commit()
    except Exception:
        # No row points at the PDF just saved; don't leave it orphaned.
        db.rollback()
        storage.delete(pdf_storage_path)
        raise
    db.refresh(version)
    return _serialize_version(version, jd.title)


@router.post("/{job_description_id}/tailor", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def tailor_job_description(
    request: Request,
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
    storage: StorageProvider = Depends(get_storage),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    result = await _tailor_for_job_description(db, jd, current_user, llm, storage)
    return {"data": result, "error": None}


@router.get("/{job_description_id}/versions")
def list_job_description_versions(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = _get_owned_jd(db, job_description_id, current_user)
    versions = db.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.job_description_id == jd.id, ResumeVersion.user_id == current_user.id)
        .order_by(ResumeVersion.version_number.desc())
    ).all()
    return {"data": [_summarize_version(v, jd.title) for v in versions], "error": None}
