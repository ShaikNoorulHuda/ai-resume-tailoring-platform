from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.jobs import _serialize
from app.core.deps import get_current_user, require_csrf_header
from app.core.job_dedup import count_sources, count_sources_batch, resolve_canonical
from app.core.job_state import (
    clear_state,
    get_or_create_state,
    get_state_row,
    list_applied,
    list_saved,
    set_state,
    state_rows_for_jobs,
)
from app.core.job_visibility import is_visible_to
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job_state import JobApplicationUpdate, JobStateUpdate

router = APIRouter()


# NOTE: /saved MUST be declared before /{job_id} — FastAPI matches routes in
# declaration order, and /{job_id} is a catch-all path param that would
# otherwise swallow "/saved" as job_id="saved" (same gotcha resume_versions.py
# solves for /compare vs /{version_id}).
@router.get("/saved")
def get_saved_jobs(
    filter_param: str | None = Query(None, alias="filter"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # `?filter=applied` is the "application_status_only" variant the
    # Applied tab (/jobs/saved?filter=applied) needs -- it surfaces every
    # job the caller applied to, including one never saved/hidden, rather
    # than list_saved's state=="saved" set.
    jobs = list_applied(db, current_user.id) if filter_param == "applied" else list_saved(db, current_user.id)
    # Batched (one query for the whole list, not one count_sources/state
    # call per saved job) -- same fix as jobs.py's search_jobs/export_jobs
    # for the identical per-job aggregate-query pattern.
    source_counts = count_sources_batch(db, [job.id for job in jobs], viewer_user_id=current_user.id)
    state_rows = state_rows_for_jobs(db, current_user.id, [job.id for job in jobs])
    return {
        "data": [_serialize(job, source_counts[job.id], state_rows.get(job.id)) for job in jobs],
        "error": None,
    }


@router.get("/{job_id}")
def get_job_detail(job_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)
    state_row = get_state_row(db, current_user.id, canonical.id)
    return {
        "data": _serialize(canonical, count_sources(db, canonical.id, viewer_user_id=current_user.id), state_row),
        "error": None,
    }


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


@router.put("/{job_id}/application", dependencies=[Depends(require_csrf_header)])
def put_job_application(
    job_id: str,
    payload: JobApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    canonical = resolve_canonical(db, job)

    state_row = get_or_create_state(db, current_user.id, canonical.id)
    if payload.status == "applied" and state_row.application_status != "applied":
        state_row.applied_at = utcnow()
    state_row.application_status = payload.status
    db.commit()
    db.refresh(state_row)
    return {
        "data": {
            "application_status": state_row.application_status,
            "applied_at": state_row.applied_at.isoformat() if state_row.applied_at else None,
        },
        "error": None,
    }
