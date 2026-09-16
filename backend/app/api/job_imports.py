import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.bulk_ops import run_analyze_batch
from app.core.bulk_tailor import run_tailor_batch
from app.core.deps import get_current_user, require_csrf_header
from app.core.import_parser import ImportParseError
from app.core.job_import_service import confirm_import, preview_import
from app.core.job_visibility import visible_to_user_clause
from app.core.rate_limit import limiter
from app.database import get_db
from app.models.bulk_operation import BulkOperation
from app.models.import_batch import ImportBatch
from app.models.job import Job
from app.models.user import User

router = APIRouter()
logger = logging.getLogger(__name__)


def _summarize_batch(batch: ImportBatch) -> dict:
    return {
        "id": batch.id,
        "original_filename": batch.original_filename,
        "uploaded_at": batch.uploaded_at.isoformat(),
        "total_rows": batch.total_rows,
        "valid_rows": batch.valid_rows,
        "duplicate_rows": batch.duplicate_rows,
        "missing_description_rows": batch.missing_description_rows,
        "invalid_rows": batch.invalid_rows,
        "status": batch.status,
    }


def _summarize_bulk_operation(op: BulkOperation) -> dict:
    return {
        "id": op.id,
        "op_type": op.op_type,
        "status": op.status,
        "total": len(op.job_ids),
        "processed_count": op.processed_count,
        "failed_count": op.failed_count,
        "failed_job_ids": op.failed_job_ids,
    }


@router.post("/import")
@limiter.limit("10/minute")
async def import_preview(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    try:
        result = preview_import(file.filename or "upload", content)
    except ImportParseError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"data": result, "error": None}


@router.post("/import/confirm", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def import_confirm(
    request: Request,
    file: UploadFile = File(...),
    mapping: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        mapping_dict = json.loads(mapping)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="mapping must be valid JSON")
    try:
        batch = confirm_import(db, current_user.id, file.filename or "upload", content, mapping_dict)
    except ImportParseError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"data": _summarize_batch(batch), "error": None}


@router.get("/imports")
def list_imports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    batches = db.scalars(
        select(ImportBatch).where(ImportBatch.user_id == current_user.id).order_by(ImportBatch.uploaded_at.desc())
    ).all()
    return {"data": [_summarize_batch(b) for b in batches], "error": None}


@router.get("/imports/{batch_id}")
def get_import(batch_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == current_user.id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    # visible_to_user_clause is redundant in practice here (every Job in
    # this batch already has imported_by_user_id == batch.user_id ==
    # current_user.id, enforced at import time -- see job_import_service.py),
    # but every Job read scoped to a user goes through it regardless, per
    # the import-privacy design in app/core/job_visibility.py.
    jobs = list(
        db.scalars(
            select(Job).where(Job.import_batch_id == batch.id, visible_to_user_clause(current_user.id))
        ).all()
    )

    # _collapse_and_serialize (local import: avoids a module-load-time cycle
    # with app.api.jobs) -- same hidden-exclusion/canonical-collapse/
    # priority-scoring tail GET /api/jobs/search?import_batch_id= uses, so
    # this route and that one can't silently drift apart on what a batch's
    # jobs look like. Unlike /search, this route carries no rate limit
    # (it's a private, already-imported batch a user is revisiting, not a
    # provider-backed search costing external quota), so the frontend's
    # batch-detail page reads jobs from here instead of a second, rated
    # /search request -- see frontend/src/app/(app)/jobs/imports/[id]/page.tsx.
    from app.api.jobs import _collapse_and_serialize

    data = _summarize_batch(batch)
    data["jobs"] = _collapse_and_serialize(db, current_user, jobs)
    return {"data": data, "error": None}


@router.post("/imports/{batch_id}/analyze", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def analyze_import_batch(
    request: Request,
    batch_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == current_user.id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    job_ids = [
        job.id
        for job in db.scalars(
            select(Job).where(
                Job.import_batch_id == batch.id,
                Job.description != "",
                visible_to_user_clause(current_user.id),
            )
        ).all()
    ]
    op = BulkOperation(user_id=current_user.id, op_type="analyze", job_ids=job_ids, status="running")
    db.add(op)
    batch.status = "analyzing"
    db.commit()
    db.refresh(op)

    background_tasks.add_task(run_analyze_batch, op.id, current_user.id, job_ids, batch.id)
    return {"data": _summarize_bulk_operation(op), "error": None}


@router.get("/bulk-operations/{op_id}")
def get_bulk_operation(op_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    op = db.scalar(select(BulkOperation).where(BulkOperation.id == op_id, BulkOperation.user_id == current_user.id))
    if op is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bulk operation not found")
    return {"data": _summarize_bulk_operation(op), "error": None}


@router.post("/imports/{batch_id}/retry-failed", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def retry_failed_analysis(
    request: Request,
    batch_id: str,
    op_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == current_user.id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    prior = db.scalar(select(BulkOperation).where(BulkOperation.id == op_id, BulkOperation.user_id == current_user.id))
    if prior is None or not prior.failed_job_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No failed jobs to retry")

    # Only the jobs that FAILED on the prior run are retried -- a job that
    # already succeeded (has `analysis` set) is never re-queued here, and
    # _analyze_one's own already-analyzed skip is a second, independent
    # guard against re-billing the LLM for it even if it somehow ended up
    # in this list.
    op = BulkOperation(user_id=current_user.id, op_type="analyze", job_ids=prior.failed_job_ids, status="running")
    db.add(op)
    batch.status = "analyzing"
    db.commit()
    db.refresh(op)

    background_tasks.add_task(run_analyze_batch, op.id, current_user.id, prior.failed_job_ids, batch.id)
    return {"data": _summarize_bulk_operation(op), "error": None}


class BulkTailorRequest(BaseModel):
    job_ids: list[str]


@router.post("/tailor-bulk", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def tailor_bulk(
    request: Request,
    payload: BulkTailorRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # visible_to_user_clause, not is_visible_to, since this filters a batch
    # of ids in one query rather than checking an already-fetched Job --
    # the same enforcement point as every other Job query scoped to a user
    # in this file (see get_import above). A job the caller can't see
    # (imported privately by someone else) is silently dropped here, same
    # as analyze_import_batch's job_ids query -- never scheduled, and never
    # surfaced as a per-job failure since the caller never should have known
    # it existed.
    visible_ids = list(
        db.scalars(
            select(Job.id).where(Job.id.in_(payload.job_ids), visible_to_user_clause(current_user.id))
        ).all()
    )
    if not visible_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="None of the requested jobs were found")

    op = BulkOperation(user_id=current_user.id, op_type="tailor", job_ids=visible_ids, status="running")
    db.add(op)
    db.commit()
    db.refresh(op)
    background_tasks.add_task(run_tailor_batch, op.id, current_user.id, visible_ids)
    return {"data": _summarize_bulk_operation(op), "error": None}
