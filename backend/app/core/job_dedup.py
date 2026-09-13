from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.job import Job


def _normalize(s: str) -> str:
    return " ".join(s.split()).strip().lower()


def find_canonical_match(db: Session, source: str, title: str, company: str, location: str) -> Job | None:
    """Linear scan over canonical jobs (duplicate_of_job_id IS NULL) from a
    DIFFERENT source than `source`, comparing normalized (title, company,
    location) triples in Python — whitespace collapsing isn't expressible
    as a portable SQL filter, and a plain scan is acceptable at this app's
    scale (job_upsert.py takes the same simple-over-optimized stance
    elsewhere). Only compares against other sources: two listings from the
    SAME source are already distinguished by (source, external_id) — Spec
    2's upsert key — so a same-source triple collision here would silently
    and permanently hide a second genuinely distinct listing from that
    source, which is not what cross-source dedup means. The scan selects
    only the (id, title, company, location) columns it actually compares,
    rather than hydrating full Job rows with their Text description and
    JSON analysis blob. Only called on the insert path of upsert_jobs; a
    fuzzier or indexed approach is explicitly future work per the Spec 3
    design doc."""
    target = (_normalize(title), _normalize(company), _normalize(location))
    candidates = db.execute(
        select(Job.id, Job.title, Job.company, Job.location)
        .where(Job.duplicate_of_job_id.is_(None), Job.source != source)
    ).all()
    for candidate_id, candidate_title, candidate_company, candidate_location in candidates:
        candidate_triple = (_normalize(candidate_title), _normalize(candidate_company), _normalize(candidate_location))
        if candidate_triple == target:
            return db.get(Job, candidate_id)
    return None


def resolve_canonical(db: Session, job: Job) -> Job:
    """Returns `job` itself if it's already canonical, else the Job its
    duplicate_of_job_id points to. Falls back to `job` itself if the
    pointed-to row is somehow gone, rather than raising."""
    if job.duplicate_of_job_id is None:
        return job
    canonical = db.get(Job, job.duplicate_of_job_id)
    return canonical if canonical is not None else job


def resolve_canonical_batch(db: Session, jobs: list[Job]) -> dict[str, Job]:
    """Batched resolve_canonical: one query fetches every job pointed to by
    any of `jobs`' duplicate_of_job_id, instead of one db.get per job.
    Keyed by the ORIGINAL job's id (not the resolved canonical's), so a
    caller looks up each input job's resolved canonical directly. Same
    fallback semantics as resolve_canonical: a job whose duplicate_of_job_id
    points at a since-deleted row resolves to itself."""
    dup_ids = {job.duplicate_of_job_id for job in jobs if job.duplicate_of_job_id is not None}
    canonicals_by_id: dict[str, Job] = {}
    if dup_ids:
        rows = db.execute(select(Job).where(Job.id.in_(dup_ids))).scalars().all()
        canonicals_by_id = {row.id: row for row in rows}

    resolved: dict[str, Job] = {}
    for job in jobs:
        if job.duplicate_of_job_id is None:
            resolved[job.id] = job
        else:
            resolved[job.id] = canonicals_by_id.get(job.duplicate_of_job_id, job)
    return resolved


def count_sources_batch(db: Session, canonical_job_ids: list[str]) -> dict[str, int]:
    """Batched count_sources: one GROUP BY query for every id in
    `canonical_job_ids`, instead of one aggregate query per id. Same
    OR-based semantics as count_sources (the canonical row itself, plus
    every row whose duplicate_of_job_id points at it) via
    COALESCE(duplicate_of_job_id, id) as the grouping key."""
    if not canonical_job_ids:
        return {}
    canon_key = func.coalesce(Job.duplicate_of_job_id, Job.id)
    rows = db.execute(
        select(canon_key.label("canon_id"), func.count())
        .where(canon_key.in_(canonical_job_ids))
        .group_by(canon_key)
    ).all()
    counts = {canon_id: count for canon_id, count in rows}
    return {canonical_job_id: counts.get(canonical_job_id, 0) for canonical_job_id in canonical_job_ids}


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
