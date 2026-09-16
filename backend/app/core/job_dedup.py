from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.job import Job


def _normalize(s: str) -> str:
    return " ".join(s.split()).strip().lower()


def fetch_canonical_candidates(db: Session, source: str, scope_user_id: str | None) -> list:
    """The candidate-fetch half of find_canonical_match, split out so a
    caller upserting many rows that share the same (source, scope_user_id)
    -- job_upsert.py's upsert_jobs, in practice every real batch -- can
    fetch this ONE query's worth of candidates ONCE and reuse it across
    every row's match check, instead of re-issuing this exact query once
    per new row (previously, an N-row import batch cost N of these
    queries). Returns exactly what find_canonical_match queried for
    before this split; see its docstring for the column/filter semantics."""
    query = select(Job.id, Job.title, Job.company, Job.location, Job.imported_by_user_id).where(
        Job.duplicate_of_job_id.is_(None), Job.source != source
    )
    if scope_user_id is None:
        query = query.where(Job.imported_by_user_id.is_(None))
    else:
        query = query.where(or_(Job.imported_by_user_id.is_(None), Job.imported_by_user_id == scope_user_id))
    return db.execute(query).all()


def find_canonical_match(
    db: Session,
    source: str,
    title: str,
    company: str,
    location: str,
    *,
    scope_user_id: str | None = None,
    candidates: list | None = None,
) -> Job | None:
    """Linear scan over canonical jobs (duplicate_of_job_id IS NULL) from a
    DIFFERENT source than `source`, comparing normalized (title, company,
    location) triples in Python — whitespace collapsing isn't expressible
    as a portable SQL filter, and a plain scan is acceptable at this app's
    scale (job_upsert.py takes the same simple-over-optimized stance
    elsewhere). Only compares against other sources: two listings from the
    SAME source are already distinguished by (source, external_id) — Spec
    2's upsert key — so a same-source triple collision here would silently
    and permanently hide a second genuinely distinct listing from that
    source, which is not what cross-source dedup means. Only called on the
    insert path of upsert_jobs; a fuzzier or indexed approach is
    explicitly future work per the Spec 3 design doc.

    `scope_user_id` is the import-privacy boundary: left at its default
    (None, every native-provider caller), the scan only ever matches other
    globally-visible jobs (imported_by_user_id IS NULL) -- a native search's
    upsert can never link to someone's private import. Passed the
    importing user's id (the import path only), the scan additionally
    allows matching that SAME user's own prior private imports, but never
    a different user's.

    `candidates`, when passed, must be exactly what
    fetch_canonical_candidates(db, source, scope_user_id) would return for
    these same (source, scope_user_id) -- skips re-querying it here. Only
    upsert_jobs passes this (one fetch per unique (source, scope_user_id)
    pair actually present in its batch, never reused across a different
    pair); every other caller leaves it None and this queries fresh, same
    as before this parameter existed."""
    target = (_normalize(title), _normalize(company), _normalize(location))
    rows = candidates if candidates is not None else fetch_canonical_candidates(db, source, scope_user_id)
    for candidate_id, candidate_title, candidate_company, candidate_location, _owner in rows:
        candidate_triple = (_normalize(candidate_title), _normalize(candidate_company), _normalize(candidate_location))
        if candidate_triple == target:
            return db.get(Job, candidate_id)
    return None


def resolve_canonical(db: Session, job: Job) -> Job:
    """Returns `job` itself if it's already canonical, else the Job its
    duplicate_of_job_id points to. Falls back to `job` itself if the
    pointed-to row is somehow gone, rather than raising. Delegates to
    resolve_canonical_batch (a single-job batch) rather than duplicating
    its fetch-and-fallback logic -- one query either way, and the two
    single-job routes that call this (job_states.py's get_job_detail/
    put_job_state/delete_job_state) can't drift from the batched routes'
    behavior."""
    return resolve_canonical_batch(db, [job])[job.id]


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


def count_sources_batch(db: Session, canonical_job_ids: list[str], *, viewer_user_id: str) -> dict[str, int]:
    """Batched count_sources: one query fetching every row matching ANY of
    `canonical_job_ids` by id or by duplicate_of_job_id, then counted in
    Python per requested id -- exactly count_sources's own OR-based
    semantics (`Job.id == X OR Job.duplicate_of_job_id == X`), applied
    independently per id, not a COALESCE(duplicate_of_job_id, id) GROUP BY.
    The two are NOT equivalent for a non-root input id (one whose own
    duplicate_of_job_id is itself set): COALESCE-grouping would file that
    row under the row it points to, not under itself, undercounting it by
    1 versus count_sources(db, that_id). Every real caller today only ever
    passes root/canonical ids (duplicate_of_job_id IS NULL --
    find_canonical_match never points at a non-root row), but this doesn't
    rely on that: it's correct for arbitrary input, same as count_sources.

    `viewer_user_id` applies the same import-privacy rule as
    visible_to_user_clause to the SIBLING rows being counted, not just the
    canonical id being queried: find_canonical_match lets a private import
    become a duplicate of an otherwise-global canonical job (see its own
    docstring), so an unscoped count here would leak a private import's
    existence to every OTHER user viewing that global job, as a source_count
    that's 1 higher than what they're actually allowed to see. Rows privately
    imported by someone else are excluded from the count entirely."""
    if not canonical_job_ids:
        return {}
    ids = list(canonical_job_ids)
    rows = db.execute(
        select(Job.id, Job.duplicate_of_job_id, Job.imported_by_user_id).where(
            or_(Job.id.in_(ids), Job.duplicate_of_job_id.in_(ids))
        )
    ).all()
    id_set = set(ids)
    counts = {canonical_job_id: 0 for canonical_job_id in ids}
    for job_id, duplicate_of_job_id, imported_by_user_id in rows:
        if imported_by_user_id is not None and imported_by_user_id != viewer_user_id:
            continue
        if job_id in id_set:
            counts[job_id] += 1
        if duplicate_of_job_id in id_set:
            counts[duplicate_of_job_id] += 1
    return counts


def count_sources(db: Session, canonical_job_id: str, *, viewer_user_id: str) -> int:
    """How many Job rows (the canonical row itself, plus every row whose
    duplicate_of_job_id points at it) share this canonical id, visible to
    `viewer_user_id` (see count_sources_batch). Delegates
    to count_sources_batch (a single-id batch) rather than duplicating its
    query -- one query either way, and job_states.py's single-job routes
    can't drift from the batched routes' counting logic."""
    return count_sources_batch(db, [canonical_job_id], viewer_user_id=viewer_user_id)[canonical_job_id]
