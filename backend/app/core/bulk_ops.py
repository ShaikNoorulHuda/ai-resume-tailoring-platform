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

from app.core.bulk_runner import run_bulk_batch
from app.core.jd_analysis import analyze_job_description
from app.core.timeutil import utcnow
from app.models.import_batch import ImportBatch
from app.models.job import Job

# Bounds concurrent LLM calls from one bulk-analyze run -- see
# bulk_runner.run_bulk_batch's max_concurrency.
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
    """The BackgroundTasks entry point. All orchestration mechanics (own
    SessionLocal sessions, per-job isolation, semaphore bound, admin
    enabled-toggle check, BulkOperation progress bookkeeping) live in
    bulk_runner.run_bulk_batch, shared with bulk_tailor.py's identically-
    shaped run_tailor_batch -- see that function's docstring for the full
    rationale. This function only supplies the per-job WORK
    (`_analyze_one`) and the one thing specific to analyze:
    `import_batch_id` flips ImportBatch.status back out of "analyzing"
    once the whole batch is done (on_batch_done below) -- without it the
    batch stayed stuck reporting "analyzing" forever after this task
    finished, permanently hiding ImportBatchDetail's Analyze/Re-analyze
    button and showing a perpetual "analyzing..." in ImportBatchList for
    any batch revisited after the triggering browser session ended."""

    def _make_process_one(llm):
        async def _process_one(job_db, job_id: str) -> None:
            await _analyze_one(job_db, llm, job_id)

        return _process_one

    def _mark_import_batch_done(db) -> None:
        batch = db.get(ImportBatch, import_batch_id)
        if batch is not None:
            batch.status = "done"

    await run_bulk_batch(
        bulk_operation_id,
        job_ids,
        max_concurrency=MAX_CONCURRENT_ANALYSES,
        make_process_one=_make_process_one,
        log_prefix="bulk analyze",
        on_batch_done=_mark_import_batch_done,
    )
