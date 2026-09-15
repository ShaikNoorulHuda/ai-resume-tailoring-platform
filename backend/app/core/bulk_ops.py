"""Background bulk-analyze processing for imported jobs.

No task queue exists in this stack (FastAPI + SQLite + slowapi) -- bulk
work runs as a FastAPI BackgroundTasks coroutine that polls/updates a
BulkOperation row for progress. This is deliberately non-durable across a
process restart (a running BulkOperation left mid-flight by a crash simply
never finishes) -- see docs/superpowers/specs for the brainstorming
decision. Never disguise this as a real durable queue.

Consumes the EXISTING analyze_job_description/compute_job_match functions
directly -- this module must never grow a second analysis or matching
engine."""

import asyncio
import logging

from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.job_matching import compute_job_match
from app.core.llm_provider import get_llm_provider_for_background
from app.core.timeutil import utcnow
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.profile import UserProfile
from app.models.user import User

logger = logging.getLogger(__name__)

# Bounds concurrent LLM calls from one bulk-analyze run, same protective
# spirit as the route-level rate limiter elsewhere in this app.
MAX_CONCURRENT_ANALYSES = 3


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _user_profile_dict(profile: UserProfile | None) -> dict:
    if profile is None:
        return {
            "remote_preference": None, "preferred_cities": [], "preferred_countries": [],
            "salary_min": None, "salary_currency": None,
        }
    return {
        "remote_preference": profile.remote_preference,
        "preferred_cities": profile.preferred_cities or [],
        "preferred_countries": profile.preferred_countries or [],
        "salary_min": profile.salary_min,
        "salary_currency": profile.salary_currency,
    }


async def _analyze_one(db, llm, job_id: str) -> None:
    """Analyzes a single job in-place and commits. A job that already has
    an `analysis` is left untouched (and never re-billed against the LLM)
    -- this is what makes retry-failed and a re-POST to /analyze safe to
    call against an already-partially-analyzed batch. Missing JD text is
    never LLM-filled -- it's a hard failure surfaced to the caller as a
    per-job failure, never fabricated."""
    job = db.get(Job, job_id)
    if job is None:
        raise RuntimeError(f"Job {job_id} no longer exists")
    if job.analysis is None:
        if not job.description:
            raise RuntimeError("Job Description missing — cannot AI-match")
        analysis = await analyze_job_description(llm, job.description)
        job.analysis = analysis
        job.analyzed_at = utcnow()
        job.skills = _dedupe(analysis["required_skills"] + analysis["preferred_skills"] + analysis["technologies"])
        job.requirements = _dedupe(
            analysis["qualifications"] + analysis["experience_requirements"] + analysis["education_requirements"]
        )
        db.commit()
        db.refresh(job)

    user = db.get(User, job.imported_by_user_id) if job.imported_by_user_id else None
    resume = user.resume if user else None
    if resume is not None:
        compute_job_match(resume.structured_profile or {}, _user_profile_dict(user.profile if user else None), job, job.analysis)


async def run_analyze_batch(bulk_operation_id: str, user_id: str, job_ids: list[str]) -> None:
    """The BackgroundTasks entry point. Opens its OWN DB session via
    SessionLocal (a request-scoped session is already closed by the time
    this runs) and its own LLM provider instance -- never reuses
    request-scoped Depends() objects, since neither survives past the
    request/response cycle that queued this task.

    Bounded to MAX_CONCURRENT_ANALYSES concurrent LLM calls. One job's
    failure is recorded and never aborts the rest of the batch -- callers
    read `failed_job_ids`/`failed_count` on the BulkOperation to see what
    needs a retry."""
    db = SessionLocal()
    llm = get_llm_provider_for_background()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_ANALYSES)

    async def _guarded(job_id: str) -> tuple[str, Exception | None]:
        async with semaphore:
            try:
                await _analyze_one(db, llm, job_id)
                return job_id, None
            except (JdAnalysisError, RuntimeError, Exception) as exc:  # noqa: BLE001 -- one bad job must never abort the batch
                logger.warning("bulk analyze failed for job %s: %s", job_id, exc)
                db.rollback()
                return job_id, exc

    # Deliberately no `finally: db.close()` here -- this session is the
    # background task's own for the rest of its life (nothing else shares
    # it), and closing it would expunge/detach the BulkOperation and Job
    # rows just committed, which breaks a caller (or test) that reads them
    # back through a still-open reference to the same session object right
    # after this coroutine returns. Letting it fall out of scope releases
    # its connection back to the pool once garbage collected, same as any
    # other short-lived script-style session in this codebase.
    results = await asyncio.gather(*(_guarded(job_id) for job_id in job_ids))
    op = db.get(BulkOperation, bulk_operation_id)
    failed = [job_id for job_id, exc in results if exc is not None]
    op.processed_count = len(job_ids) - len(failed)
    op.failed_count = len(failed)
    op.failed_job_ids = failed
    op.status = "done"
    db.commit()
