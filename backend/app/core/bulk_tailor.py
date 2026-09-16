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

from sqlalchemy import select

from app.core.bulk_runner import run_bulk_batch
from app.core.job_visibility import is_visible_to
from app.core.storage import get_storage_for_background
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.user import User

# Bounds concurrent LLM calls from one bulk-tailor run -- see
# bulk_runner.run_bulk_batch's max_concurrency.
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
    """The BackgroundTasks entry point. All orchestration mechanics (own
    SessionLocal sessions, per-job isolation, semaphore bound, admin
    enabled-toggle check, BulkOperation progress bookkeeping) live in
    bulk_runner.run_bulk_batch, shared with bulk_ops.py's identically-
    shaped run_analyze_batch -- see that function's docstring for the full
    rationale. This function only supplies the per-job WORK (`_tailor_one`,
    closing over `storage` and `user_id`, which `_analyze_one` doesn't
    need)."""

    def _make_process_one(llm):
        storage = get_storage_for_background()

        async def _process_one(job_db, job_id: str) -> None:
            await _tailor_one(job_db, llm, storage, user_id, job_id)

        return _process_one

    await run_bulk_batch(
        bulk_operation_id,
        job_ids,
        max_concurrency=MAX_CONCURRENT_TAILORS,
        make_process_one=_make_process_one,
        log_prefix="bulk tailor",
    )
