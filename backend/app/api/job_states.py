from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.jobs import _serialize
from app.core.deps import get_current_user, require_csrf_header
from app.core.job_dedup import count_sources, count_sources_batch, resolve_canonical
from app.core.job_state import clear_state, get_state, list_saved, set_state
from app.core.job_visibility import is_visible_to
from app.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job_state import JobStateUpdate

router = APIRouter()


# NOTE: /saved MUST be declared before /{job_id} — FastAPI matches routes in
# declaration order, and /{job_id} is a catch-all path param that would
# otherwise swallow "/saved" as job_id="saved" (same gotcha resume_versions.py
# solves for /compare vs /{version_id}).
@router.get("/saved")
def get_saved_jobs(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    jobs = list_saved(db, current_user.id)
    # Batched (one query for the whole list, not one count_sources call per
    # saved job) -- same fix as jobs.py's search_jobs/export_jobs for the
    # identical per-job aggregate-query pattern.
    source_counts = count_sources_batch(db, [job.id for job in jobs])
    return {"data": [_serialize(job, source_counts[job.id], "saved") for job in jobs], "error": None}


@router.get("/{job_id}")
def get_job_detail(job_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    state = get_state(db, current_user.id, canonical.id)
    return {"data": _serialize(canonical, count_sources(db, canonical.id), state), "error": None}


@router.put("/{job_id}/state", dependencies=[Depends(require_csrf_header)])
def put_job_state(
    job_id: str,
    payload: JobStateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    set_state(db, current_user.id, canonical.id, payload.state)
    return {"data": {"state": payload.state}, "error": None}


@router.delete("/{job_id}/state", dependencies=[Depends(require_csrf_header)])
def delete_job_state(job_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    clear_state(db, current_user.id, canonical.id)
    return {"data": {"state": None}, "error": None}
