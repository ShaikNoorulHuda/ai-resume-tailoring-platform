from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.job_state import JobState


def get_state(db: Session, user_id: str, job_id: str) -> str | None:
    return db.scalar(select(JobState.state).where(JobState.user_id == user_id, JobState.job_id == job_id))


def get_state_row(db: Session, user_id: str, job_id: str) -> JobState | None:
    """Same lookup as `get_state`, but returns the full row so a caller can
    also read `application_status`/`applied_at` -- `get_state` stays
    string-only for its existing callers/tests."""
    return db.scalar(select(JobState).where(JobState.user_id == user_id, JobState.job_id == job_id))


def _get_or_create_row(db: Session, user_id: str, job_id: str) -> JobState:
    """Shared upsert-lookup for the unique (user_id, job_id) pair -- both
    `set_state` and `get_or_create_state` call this instead of duplicating
    the query. A freshly created row starts with `state=None` (neutral --
    neither saved nor hidden) since it may exist purely to carry
    `application_status` for a job the caller never saved/hid."""
    row = get_state_row(db, user_id, job_id)
    if row is None:
        row = JobState(user_id=user_id, job_id=job_id, state=None)
        db.add(row)
    return row


def set_state(db: Session, user_id: str, job_id: str, state: str) -> JobState:
    """Upserts on the unique (user_id, job_id) pair — save and hide are
    mutually exclusive, so setting one while the other is stored overwrites
    the existing row's `state` rather than adding a second row."""
    row = _get_or_create_row(db, user_id, job_id)
    row.state = state
    db.commit()
    db.refresh(row)
    return row


def get_or_create_state(db: Session, user_id: str, job_id: str) -> JobState:
    """Returns the (user_id, job_id) JobState row, creating a neutral one
    (`state=None`) if none exists yet. Used by the application-tracking
    route so applying to a job that was never saved/hidden still has a row
    to store `application_status`/`applied_at` on -- caller is responsible
    for committing after making further changes to the returned row."""
    return _get_or_create_row(db, user_id, job_id)


def clear_state(db: Session, user_id: str, job_id: str) -> None:
    """Clears the save/hide decision. If the row also carries application
    tracking data -- an `application_status` or, independently, an
    `applied_at` (a status can be nulled back to None via PUT /application
    while `applied_at` deliberately survives, to preserve the record of when
    the user originally applied) -- the row is kept with `state` nulled out
    rather than deleted outright. Otherwise clearing "saved" (or unsaving
    after the status was already cleared) would silently wipe the user's
    application tracking for that job."""
    existing = get_state_row(db, user_id, job_id)
    if existing is None:
        return
    if existing.application_status is not None or existing.applied_at is not None:
        existing.state = None
    else:
        db.delete(existing)
    db.commit()


def list_saved(db: Session, user_id: str) -> list[Job]:
    return list(
        db.scalars(
            select(Job)
            .join(JobState, JobState.job_id == Job.id)
            .where(JobState.user_id == user_id, JobState.state == "saved")
            .order_by(JobState.updated_at.desc())
        ).all()
    )


def list_applied(db: Session, user_id: str) -> list[Job]:
    """Jobs the caller applied to (a non-null `application_status`),
    regardless of `state` -- a job applied to but never saved/hidden still
    has a JobState row (see get_or_create_state) and must be included, and
    a job merely saved (state="saved", application_status still None) must
    NOT be. Backs the Applied tab's `?filter=applied` variant of GET
    /saved, which is a different set than list_saved's state=="saved"."""
    return list(
        db.scalars(
            select(Job)
            .join(JobState, JobState.job_id == Job.id)
            .where(JobState.user_id == user_id, JobState.application_status.isnot(None))
            .order_by(JobState.updated_at.desc())
        ).all()
    )


def hidden_job_ids(db: Session, user_id: str) -> set[str]:
    return set(
        db.scalars(select(JobState.job_id).where(JobState.user_id == user_id, JobState.state == "hidden")).all()
    )


def state_for_jobs(db: Session, user_id: str, job_ids: list[str]) -> dict[str, str]:
    """One batch query so a caller annotating a page of results doesn't run
    N queries — one per job — to look up each one's state."""
    if not job_ids:
        return {}
    rows = db.execute(
        select(JobState.job_id, JobState.state).where(JobState.user_id == user_id, JobState.job_id.in_(job_ids))
    ).all()
    return {job_id: state for job_id, state in rows}


def state_rows_for_jobs(db: Session, user_id: str, job_ids: list[str]) -> dict[str, JobState]:
    """Same batching rationale as `state_for_jobs`, but returns the full
    rows so a caller (`_serialize`) can also read
    `application_status`/`applied_at`, not just `state`."""
    if not job_ids:
        return {}
    rows = db.scalars(select(JobState).where(JobState.user_id == user_id, JobState.job_id.in_(job_ids))).all()
    return {row.job_id: row for row in rows}
