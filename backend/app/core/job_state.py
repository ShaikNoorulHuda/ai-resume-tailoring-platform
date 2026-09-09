from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.job_state import JobState


def get_state(db: Session, user_id: str, job_id: str) -> str | None:
    return db.scalar(select(JobState.state).where(JobState.user_id == user_id, JobState.job_id == job_id))


def set_state(db: Session, user_id: str, job_id: str, state: str) -> JobState:
    """Upserts on the unique (user_id, job_id) pair — save and hide are
    mutually exclusive, so setting one while the other is stored overwrites
    the existing row's `state` rather than adding a second row."""
    existing = db.scalar(select(JobState).where(JobState.user_id == user_id, JobState.job_id == job_id))
    if existing is not None:
        existing.state = state
    else:
        existing = JobState(user_id=user_id, job_id=job_id, state=state)
        db.add(existing)
    db.commit()
    db.refresh(existing)
    return existing


def clear_state(db: Session, user_id: str, job_id: str) -> None:
    existing = db.scalar(select(JobState).where(JobState.user_id == user_id, JobState.job_id == job_id))
    if existing is not None:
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
