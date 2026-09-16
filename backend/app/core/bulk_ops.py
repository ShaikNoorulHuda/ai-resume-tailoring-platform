"""Background bulk-analyze processing for imported jobs.

No task queue exists in this stack (FastAPI + SQLite + slowapi) -- bulk
work runs as a FastAPI BackgroundTasks coroutine that polls/updates a
BulkOperation row for progress. This is deliberately non-durable across a
process restart (a running BulkOperation left mid-flight by a crash simply
never finishes) -- see docs/superpowers/specs for the brainstorming
decision. Never disguise this as a real durable queue.

Consumes the EXISTING analyze_job_description function directly -- this
module must never grow a second analysis engine. It does not compute or
persist a match score: compute_job_match is a pure, request-time
computation (see app/api/jobs.py) and deliberately stays out of this
per-job path -- see _analyze_one's docstring for why."""

import asyncio
import logging

from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.llm_provider import get_llm_provider_for_background
from app.core.provider_settings import ProviderDisabledError
from app.core.timeutil import utcnow
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.import_batch import ImportBatch
from app.models.job import Job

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


async def _analyze_one(db, llm, job_id: str) -> None:
    """Analyzes a single job in-place and commits. A job that already has
    an `analysis` is left untouched (and never re-billed against the LLM)
    -- this is what makes retry-failed and a re-POST to /analyze safe to
    call against an already-partially-analyzed batch. Missing JD text is
    never LLM-filled -- it's a hard failure surfaced to the caller as a
    per-job failure, never fabricated.

    Populates job.analysis only. Bulk-analyze does not compute a match
    score -- compute_job_match is a pure, uncached computation that every
    other consumer of it (app/api/jobs.py) already calls fresh at
    request-time, so caching it here would just be a second, staler source
    of truth. It's also unrelated to whether the JD analysis itself
    succeeded, so it must not share this function's try/except with the
    caller -- a match-computation failure must never get a job wrongly
    recorded in failed_job_ids after its (expensive, already-committed)
    JD analysis in fact succeeded."""
    job = db.get(Job, job_id)
    if job is None:
        raise RuntimeError(f"Job {job_id} no longer exists")
    if job.analysis is None:
        if not job.description:
            raise RuntimeError("Job Description missing — cannot analyze")
        analysis = await analyze_job_description(llm, job.description)
        job.analysis = analysis
        job.analyzed_at = utcnow()
        job.skills = _dedupe(analysis["required_skills"] + analysis["preferred_skills"] + analysis["technologies"])
        job.requirements = _dedupe(
            analysis["qualifications"] + analysis["experience_requirements"] + analysis["education_requirements"]
        )
        db.commit()
        db.refresh(job)


async def run_analyze_batch(bulk_operation_id: str, user_id: str, job_ids: list[str], import_batch_id: str) -> None:
    """The BackgroundTasks entry point. Opens its OWN DB session via
    SessionLocal (a request-scoped session is already closed by the time
    this runs) and its own LLM provider instance -- never reuses
    request-scoped Depends() objects, since neither survives past the
    request/response cycle that queued this task.

    Bounded to MAX_CONCURRENT_ANALYSES concurrent LLM calls. One job's
    failure is recorded and never aborts the rest of the batch -- callers
    read `failed_job_ids`/`failed_count` on the BulkOperation to see what
    needs a retry.

    Each concurrently-gathered job gets its OWN SessionLocal() session
    (opened and closed inside `_guarded`), not a session shared across the
    gather. A shared session's `.rollback()` on one job's failure would
    discard every other still-in-flight job's uncommitted work, and one
    job's `.commit()` would prematurely persist another's -- a real risk
    once `analyze_job_description`'s `await` genuinely suspends (this
    module's fake-LLM tests never do, so this couldn't be caught by
    running them). The outer `db` session below is only ever touched
    before/after the gather completes, never concurrently, so sharing it
    for the BulkOperation update is safe.

    Closes its own session in `finally`, same as every other SessionLocal()
    consumer in this codebase (app/database.py's get_db) -- this is the
    only thing standing between a bulk-analyze run and connection-pool
    exhaustion under concurrent requests, and it's also what releases the
    session/transaction if anything above raises before this point.

    `import_batch_id` exists so this can also flip ImportBatch.status back
    out of "analyzing" (set by the route before scheduling this task) once
    done -- without it the batch stayed stuck reporting "analyzing"
    forever after this task finished, permanently hiding
    ImportBatchDetail's Analyze/Re-analyze button and showing a perpetual
    "analyzing..." in ImportBatchList for any batch revisited after the
    triggering browser session ended.

    Checks the admin enabled-toggle via get_llm_provider_for_background(db)
    before any job's LLM call -- if an admin has disabled the provider,
    every job in this batch is recorded failed (not silently skipped, not
    a crash that leaves the BulkOperation/ImportBatch stuck "running"/
    "analyzing" forever) and the LLM is never actually called."""
    db = SessionLocal()
    try:
        try:
            llm = get_llm_provider_for_background(db)
        except ProviderDisabledError:
            op = db.get(BulkOperation, bulk_operation_id)
            op.processed_count = 0
            op.failed_count = len(job_ids)
            op.failed_job_ids = list(job_ids)
            op.status = "done"
            batch = db.get(ImportBatch, import_batch_id)
            if batch is not None:
                batch.status = "done"
            db.commit()
            return

        semaphore = asyncio.Semaphore(MAX_CONCURRENT_ANALYSES)

        async def _guarded(job_id: str) -> tuple[str, Exception | None]:
            async with semaphore:
                job_db = SessionLocal()
                try:
                    await _analyze_one(job_db, llm, job_id)
                    return job_id, None
                except (JdAnalysisError, RuntimeError, Exception) as exc:  # noqa: BLE001 -- one bad job must never abort the batch
                    logger.warning("bulk analyze failed for job %s: %s", job_id, exc)
                    job_db.rollback()
                    return job_id, exc
                finally:
                    job_db.close()

        results = await asyncio.gather(*(_guarded(job_id) for job_id in job_ids))
        op = db.get(BulkOperation, bulk_operation_id)
        failed = [job_id for job_id, exc in results if exc is not None]
        op.processed_count = len(job_ids) - len(failed)
        op.failed_count = len(failed)
        op.failed_job_ids = failed
        op.status = "done"
        batch = db.get(ImportBatch, import_batch_id)
        if batch is not None:
            batch.status = "done"
        db.commit()
    finally:
        db.close()
