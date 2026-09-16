"""Background bulk-tailor processing for imported jobs.

Same non-durable-BackgroundTasks shape as app/core/bulk_ops.py's
run_analyze_batch (no task queue in this stack -- see that module's
docstring for the design rationale). This module is the sibling entry
point for op_type="tailor": it bridges each imported Job to a JobDescription
(find-or-create, never duplicating one across repeated runs) and then hands
that off to the EXISTING tailor pipeline -- app/api/job_descriptions.py's
_tailor_for_job_description -- so this module never grows a second
matching/tailoring engine of its own.

Imported jobs are private per user (see app/core/job_visibility.py) -- every
job this module touches is re-checked against is_visible_to before any
work happens on it, even though the /tailor-bulk route already filtered the
job_ids it schedules. A job the caller can't see, or that has no
description, is recorded as a per-job failure and never fabricated or
silently skipped."""

import asyncio
import logging

from fastapi import HTTPException
from sqlalchemy import select

from app.core.job_visibility import is_visible_to
from app.core.llm_provider import get_llm_provider_for_background
from app.core.provider_settings import ProviderDisabledError
from app.core.storage import get_storage_for_background
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.user import User

logger = logging.getLogger(__name__)

# Bounds concurrent LLM calls from one bulk-tailor run, same protective
# spirit as MAX_CONCURRENT_ANALYSES in app/core/bulk_ops.py.
MAX_CONCURRENT_TAILORS = 3


async def _bridge_job_description(db, job: Job, user: User) -> JobDescription:
    """Find-or-create the JobDescription a bulk-tailor run needs to drive
    the existing tailor pipeline, keyed on (job_id, user_id) -- the same
    idempotency key create_job_description's job_id find-or-create branch
    uses (app/api/job_descriptions.py), so a JobDescription bridged here is
    indistinguishable from, and reusable by, one a user creates by hand via
    a repeat POST with the same job_id."""
    existing = db.scalar(
        select(JobDescription).where(JobDescription.job_id == job.id, JobDescription.user_id == user.id)
    )
    if existing is not None:
        return existing
    jd = JobDescription(
        user_id=user.id,
        title=f"{job.title} at {job.company}"[:255],
        source="pasted",
        raw_text=job.description,
        job_id=job.id,
    )
    db.add(jd)
    db.commit()
    db.refresh(jd)
    return jd


async def _tailor_one(db, llm, storage, user_id: str, job_id: str) -> None:
    from app.api.job_descriptions import _tailor_for_job_description  # local import avoids a circular import at module load

    job = db.get(Job, job_id)
    if job is None or not is_visible_to(job, user_id):
        raise RuntimeError(f"Job {job_id} not visible to user {user_id}")
    if not job.description:
        raise RuntimeError("Job Description missing — cannot tailor")
    user = db.get(User, user_id)
    jd = await _bridge_job_description(db, job, user)
    await _tailor_for_job_description(db, jd, user, llm, storage)


async def run_tailor_batch(bulk_operation_id: str, user_id: str, job_ids: list[str]) -> None:
    """The BackgroundTasks entry point. Opens its OWN DB session via
    SessionLocal and its own LLM/storage provider instances -- a
    request-scoped session/Depends() is already gone by the time this runs.

    Bounded to MAX_CONCURRENT_TAILORS concurrent LLM calls. One job's
    failure is recorded in failed_job_ids and never aborts the rest of the
    batch. Closes its own session in `finally`, same as run_analyze_batch --
    this is what releases the session/transaction if anything above raises
    before that point, and what keeps a bulk-tailor run from leaking a
    connection out of the pool.

    Each concurrently-gathered job gets its OWN SessionLocal() session
    (opened and closed inside `_guarded`), never the outer `db` shared
    across the gather -- see run_analyze_batch's docstring in bulk_ops.py
    for why a shared session's rollback()/commit() on one job would
    corrupt another still-in-flight job's uncommitted state (the tailor
    pipeline's multiple real await points make this the more, not less,
    exposed of the two sibling modules). The outer `db` is only touched
    before/after the gather completes, never concurrently.

    Checks the admin enabled-toggle via get_llm_provider_for_background(db)
    before any job's LLM call, same as run_analyze_batch -- if an admin
    has disabled the provider, every job in this batch is recorded failed
    instead of the LLM being silently called anyway or this coroutine
    crashing and leaving the BulkOperation stuck "running" forever."""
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
            db.commit()
            return

        storage = get_storage_for_background()
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_TAILORS)

        async def _guarded(job_id: str) -> tuple[str, Exception | None]:
            async with semaphore:
                job_db = SessionLocal()
                try:
                    await _tailor_one(job_db, llm, storage, user_id, job_id)
                    return job_id, None
                except (HTTPException, RuntimeError, Exception) as exc:  # noqa: BLE001 -- one bad job must never abort the batch
                    logger.warning("bulk tailor failed for job %s: %s", job_id, exc)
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
        db.commit()
    finally:
        db.close()
