from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.job import Job
from app.schemas.job import NormalizedJob


def _apply_fields(job: Job, normalized: NormalizedJob) -> None:
    job.title = normalized.title
    job.company = normalized.company
    job.location = normalized.location
    job.salary_min = normalized.salary_min
    job.salary_max = normalized.salary_max
    job.currency = normalized.currency
    job.employment_type = normalized.employment_type
    job.description = normalized.description
    job.requirements = normalized.requirements
    job.skills = normalized.skills
    job.url = normalized.url
    job.posted_at = normalized.posted_at
    job.remote_type = normalized.remote_type


def upsert_jobs(db: Session, normalized_jobs: list[NormalizedJob]) -> list[Job]:
    """Upserts each NormalizedJob into the jobs table keyed on
    (source, external_id): updates every field + bumps last_seen_at for an
    existing row, inserts a new row with first_seen_at == last_seen_at for
    a new one. One shared timestamp for the whole batch (a single search's
    results all "arrive" at the same moment). One commit for the batch."""
    now = utcnow()
    result: list[Job] = []
    for normalized in normalized_jobs:
        existing = db.scalar(
            select(Job).where(Job.source == normalized.source, Job.external_id == normalized.external_id)
        )
        if existing is not None:
            _apply_fields(existing, normalized)
            existing.last_seen_at = now
            result.append(existing)
        else:
            job = Job(source=normalized.source, external_id=normalized.external_id, first_seen_at=now, last_seen_at=now)
            _apply_fields(job, normalized)
            db.add(job)
            result.append(job)
    db.commit()
    for job in result:
        db.refresh(job)
    return result
