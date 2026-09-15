import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.import_parser import ImportParseError
from app.core.job_import_service import confirm_import, preview_import
from app.core.rate_limit import limiter
from app.database import get_db
from app.models.import_batch import ImportBatch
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
    return {"data": _summarize_batch(batch), "error": None}
