"""Shared BackgroundTasks orchestration for bulk-analyze (bulk_ops.py) and
bulk-tailor (bulk_tailor.py) -- semaphore-bounded concurrent per-job work,
each job on its own SessionLocal() session, BulkOperation progress
bookkeeping, and the admin enabled-toggle check before any LLM call. See
bulk_ops.py's run_analyze_batch for the full design rationale (no task
queue in this stack, non-durable-across-restart, per-job-session
isolation) -- this module only factors out the mechanics the two sibling
modules were hand-duplicating (and had already started to drift on --
their per-job exception-type tuples differed for the same catch-all
pattern). Per-job WORK (what actually happens to a Job) stays in each
sibling module; this module never grows an opinion about that."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.llm_provider import LLMProvider, get_llm_provider_for_background
from app.core.provider_settings import ProviderDisabledError
from app.database import SessionLocal
from app.models.bulk_operation import BulkOperation

logger = logging.getLogger(__name__)


async def run_bulk_batch(
    bulk_operation_id: str,
    job_ids: list[str],
    *,
    max_concurrency: int,
    make_process_one: Callable[[LLMProvider], Callable[[Session, str], Awaitable[None]]],
    log_prefix: str,
    on_batch_done: Callable[[Session], None] | None = None,
) -> None:
    """Opens its OWN outer DB session via SessionLocal (a request-scoped
    session is already closed by the time a BackgroundTasks coroutine
    runs) -- closed in `finally`, same as every other SessionLocal()
    consumer in this codebase (app/database.py's get_db).

    Checks the admin enabled-toggle via get_llm_provider_for_background(db)
    before any job's LLM call -- if an admin has disabled the provider,
    every job in this batch is recorded failed (never silently skipped,
    never a crash that leaves the BulkOperation stuck "running" forever)
    and the LLM is never actually constructed or called.

    `make_process_one(llm)` is called ONCE per run (not once per job) with
    the single shared LLMProvider this run's admin-check produced, and
    must return the actual per-job coroutine `process_one(job_db, job_id)`
    -- lets each caller close over whatever extra dependencies it needs
    (bulk_tailor.py needs a storage provider and a user_id too; bulk_ops.py
    needs nothing extra) without this shared runner needing to know about
    either. Only called on the provider-enabled path, so a caller building
    an extra dependency lazily inside it (see bulk_tailor.py) never pays
    that cost on the disabled early-exit.

    Bounded to `max_concurrency` concurrent LLM calls, same protective
    spirit as the route-level rate limiters elsewhere in this app. One
    job's failure is recorded and never aborts the rest of the batch --
    callers read failed_job_ids/failed_count on the BulkOperation to see
    what needs a retry.

    Each concurrently-gathered job gets its OWN SessionLocal() session
    (opened and closed inside `_guarded`), never the outer `db` shared
    across the gather. A shared session's `.rollback()` on one job's
    failure would discard every other still-in-flight job's uncommitted
    work, and one job's `.commit()` would prematurely persist another's --
    a real risk once a per-job `await` genuinely suspends (fake-LLM tests
    never do, so this couldn't be caught by running them). The outer `db`
    is only ever touched before/after the gather completes, never
    concurrently, so sharing it for the BulkOperation update (and
    `on_batch_done`) is safe.

    `on_batch_done(db)`, when given, runs once against the OUTER db
    session right before the final commit -- on BOTH the normal
    completion path and the provider-disabled early-exit path, since
    either way the batch is finished and any caller-specific "we're done"
    bookkeeping (bulk_ops.py uses this to flip ImportBatch.status back out
    of "analyzing") needs to happen regardless of which path got there."""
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
            if on_batch_done is not None:
                on_batch_done(db)
            db.commit()
            return

        process_one = make_process_one(llm)
        semaphore = asyncio.Semaphore(max_concurrency)

        def _count(job_db: Session, column) -> None:
            # Live progress for the polling UI: a long batch would otherwise
            # read 0/N until the final write. An atomic SQL increment, so
            # concurrent jobs never lose each other's counts; the final
            # write below sets the same totals again.
            try:
                job_db.execute(
                    update(BulkOperation).where(BulkOperation.id == bulk_operation_id).values({column: column + 1})
                )
                job_db.commit()
            except Exception:  # noqa: BLE001 -- progress is cosmetic, never fail the job over it
                job_db.rollback()
                logger.warning("%s progress update failed for op %s", log_prefix, bulk_operation_id, exc_info=True)

        async def _guarded(job_id: str) -> tuple[str, Exception | None]:
            async with semaphore:
                job_db = SessionLocal()
                try:
                    await process_one(job_db, job_id)
                    _count(job_db, BulkOperation.processed_count)
                    return job_id, None
                except Exception as exc:  # noqa: BLE001 -- one bad job must never abort the batch
                    logger.warning("%s failed for job %s: %s", log_prefix, job_id, exc)
                    job_db.rollback()
                    _count(job_db, BulkOperation.failed_count)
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
        if on_batch_done is not None:
            on_batch_done(db)
        db.commit()
    finally:
        db.close()
