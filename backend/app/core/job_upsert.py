from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.experience_level import experience_level
from app.core.job_dedup import find_canonical_match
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
    job.experience_level = experience_level(normalized.title, normalized.description)
    job.source_type = normalized.source_type
    job.imported_by_user_id = normalized.imported_by_user_id
    job.import_batch_id = normalized.import_batch_id
    job.original_source_label = normalized.original_source_label
    job.import_raw = normalized.import_raw


def _find_existing(db: Session, normalized: NormalizedJob) -> Job | None:
    return db.scalar(
        select(Job).where(Job.source == normalized.source, Job.external_id == normalized.external_id)
    )


def _upsert_one(db: Session, normalized: NormalizedJob, now: datetime) -> Job:
    existing = _find_existing(db, normalized)
    if existing is not None:
        _apply_fields(existing, normalized)
        existing.last_seen_at = now
        return existing

    # The jobs table is global/shared, so a concurrent request can insert
    # the same (source, external_id) between our SELECT above and this
    # INSERT. A SAVEPOINT lets just this insert fail and roll back without
    # poisoning the whole batch's outer transaction; on a race loss, fall
    # through to updating the row the other request created.
    #
    # Dedup is evaluated only here, on the genuine-insert path — a row
    # reached via _find_existing above is an update, not a new dedup
    # candidate, and duplicate_of_job_id is never touched on that path.
    try:
        with db.begin_nested():
            canonical = find_canonical_match(
                db, normalized.source, normalized.title, normalized.company, normalized.location,
                scope_user_id=normalized.imported_by_user_id,
            )
            job = Job(
                source=normalized.source, external_id=normalized.external_id,
                first_seen_at=now, last_seen_at=now,
                duplicate_of_job_id=canonical.id if canonical is not None else None,
            )
            _apply_fields(job, normalized)
            db.add(job)
            db.flush()
        return job
    except IntegrityError:
        existing = _find_existing(db, normalized)
        if existing is None:
            raise  # some other integrity error - don't swallow it
        _apply_fields(existing, normalized)
        existing.last_seen_at = now
        return existing


def upsert_jobs(db: Session, normalized_jobs: list[NormalizedJob]) -> list[Job]:
    """Upserts each NormalizedJob into the jobs table keyed on
    (source, external_id): updates every field + bumps last_seen_at for an
    existing row, inserts a new row with first_seen_at == last_seen_at for
    a new one. One shared timestamp for the whole batch (a single search's
    results all "arrive" at the same moment). One commit for the batch.

    The jobs table is global/shared across all users, so concurrent
    requests upserting the same (source, external_id) is expected; see
    _upsert_one for the SAVEPOINT-based race recovery."""
    now = utcnow()
    result: list[Job] = []
    for normalized in normalized_jobs:
        result.append(_upsert_one(db, normalized, now))
    db.commit()
    for job in result:
        db.refresh(job)
    return result
