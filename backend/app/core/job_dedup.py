from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.job import Job


def _normalize(s: str) -> str:
    return " ".join(s.split()).strip().lower()


def find_canonical_match(db: Session, title: str, company: str, location: str) -> Job | None:
    """Linear scan over canonical jobs (duplicate_of_job_id IS NULL),
    comparing normalized (title, company, location) triples in Python —
    whitespace collapsing isn't expressible as a portable SQL filter, and a
    plain scan is acceptable at this app's scale (job_upsert.py takes the
    same simple-over-optimized stance elsewhere). Only called on the insert
    path of upsert_jobs; a fuzzier or indexed approach is explicitly future
    work per the Spec 3 design doc."""
    target = (_normalize(title), _normalize(company), _normalize(location))
    canonicals = db.scalars(select(Job).where(Job.duplicate_of_job_id.is_(None))).all()
    for candidate in canonicals:
        candidate_triple = (_normalize(candidate.title), _normalize(candidate.company), _normalize(candidate.location))
        if candidate_triple == target:
            return candidate
    return None


def resolve_canonical(db: Session, job: Job) -> Job:
    """Returns `job` itself if it's already canonical, else the Job its
    duplicate_of_job_id points to. Falls back to `job` itself if the
    pointed-to row is somehow gone, rather than raising."""
    if job.duplicate_of_job_id is None:
        return job
    canonical = db.get(Job, job.duplicate_of_job_id)
    return canonical if canonical is not None else job


def count_sources(db: Session, canonical_job_id: str) -> int:
    """How many Job rows (the canonical row itself, plus every row whose
    duplicate_of_job_id points at it) share this canonical id."""
    return (
        db.scalar(
            select(func.count())
            .select_from(Job)
            .where(or_(Job.id == canonical_job_id, Job.duplicate_of_job_id == canonical_job_id))
        )
        or 0
    )
