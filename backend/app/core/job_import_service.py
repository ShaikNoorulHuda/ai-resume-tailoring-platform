import hashlib

from sqlalchemy.orm import Session

from app.core.import_column_detection import detect_columns
from app.core.import_normalizer import normalize_row
from app.core.import_parser import parse_upload
from app.core.job_upsert import upsert_jobs
from app.models.import_batch import ImportBatch
from app.schemas.job import NormalizedJob

PREVIEW_ROW_COUNT = 10


def _external_id_for(job: NormalizedJob) -> str:
    """Apply URL when present (stable across re-uploads of the same file --
    a re-import updates the row instead of duplicating it); otherwise a
    hash of (title, company, location); ImportBatch.duplicate_rows counts
    only a same-file *internal* repeat, never a re-upload of the same
    file (that's an update, tracked separately -- see confirm_import)."""
    if job.url:
        return job.url
    key = f"{job.title}|{job.company}|{job.location}".lower()
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def _source_type_for(filename: str) -> str:
    return "external_excel" if filename.lower().endswith(".xlsx") else "external_csv"


def preview_import(filename: str, content: bytes) -> dict:
    """Fully in-memory: parses + normalizes the upload to compute the
    detected mapping and row counts, but never touches the database and
    never assigns external_id/batch/user fields -- see the module docstring
    in job_imports.py / task-4-brief.md's design note for why preview and
    confirm both re-parse the raw upload instead of caching parsed rows
    server-side between the two calls."""
    headers, rows = parse_upload(filename, content)
    mapping = detect_columns(headers)

    total = len(rows)
    valid = 0
    missing_description = 0
    invalid = 0
    preview_rows = []
    for row in rows:
        job, validation = normalize_row(row, mapping)
        if not validation.valid:
            invalid += 1
            continue
        valid += 1
        if job.description == "":
            missing_description += 1
        if len(preview_rows) < PREVIEW_ROW_COUNT:
            preview_rows.append({
                "title": job.title, "company": job.company, "location": job.location,
                "flag": validation.reason,
            })

    return {
        "mapping": mapping,
        "headers": headers,
        "total_rows": total,
        "valid_rows": valid,
        "missing_description_rows": missing_description,
        "invalid_rows": invalid,
        "preview_rows": preview_rows,
    }


def confirm_import(
    db: Session, user_id: str, filename: str, content: bytes, mapping: dict[str, str | None]
) -> ImportBatch:
    """Re-parses the same upload (see preview_import's docstring), then
    persists an ImportBatch plus one Job per valid row via job_upsert's
    shared upsert path.

    Privacy/dedup: `imported_by_user_id=user_id` is set on every
    NormalizedJob built here, and `source` is scoped to this user
    (f"external:{user_id}") so the (source, external_id) unique key can
    never collide across two different users' imports of the same file --
    each user's re-import of the same row updates their OWN prior row in
    place (see _external_id_for), never another user's. `upsert_jobs` ->
    `find_canonical_match` reads `imported_by_user_id` off each
    NormalizedJob as `scope_user_id`, so cross-source dedup here can only
    ever link to a globally-visible job or to this same user's own prior
    imports -- never to a different user's private import. `user_id` must
    always be a real authenticated user id (routes only ever pass
    `current_user.id` from `Depends(get_current_user)`); defensively guard
    against a blank value anyway rather than silently importing as
    "no owner" (which would make the row globally visible)."""
    if not user_id:
        raise ValueError("confirm_import requires an authenticated user_id")

    headers, rows = parse_upload(filename, content)
    source = f"external:{user_id}"
    source_type = _source_type_for(filename)

    normalized_jobs: list[NormalizedJob] = []
    invalid_count = 0
    missing_description_count = 0
    seen_external_ids: set[str] = set()
    duplicate_count = 0

    batch = ImportBatch(
        user_id=user_id, original_filename=filename, column_mapping=mapping,
        total_rows=len(rows), valid_rows=0, duplicate_rows=0,
        missing_description_rows=0, invalid_rows=0, status="pending",
    )
    db.add(batch)
    db.flush()  # assigns batch.id without committing yet

    for row in rows:
        job, validation = normalize_row(row, mapping)
        if not validation.valid:
            invalid_count += 1
            continue

        external_id = _external_id_for(job)
        if external_id in seen_external_ids:
            duplicate_count += 1
            continue  # same file lists the same job twice -- one row, not two
        seen_external_ids.add(external_id)

        # Counted only for rows that actually survive to be imported --
        # counting this before the duplicate check above would inflate
        # missing_description_rows for a duplicate row that's never
        # actually imported (`continue`d away above).
        if job.description == "":
            missing_description_count += 1

        normalized_jobs.append(
            job.model_copy(update={
                "external_id": external_id,
                "source": source,
                "source_type": source_type,
                "imported_by_user_id": user_id,
                "import_batch_id": batch.id,
            })
        )

    upsert_jobs(db, normalized_jobs)

    batch.valid_rows = len(normalized_jobs)
    batch.duplicate_rows = duplicate_count
    batch.missing_description_rows = missing_description_count
    batch.invalid_rows = invalid_count
    # "done" here means the import itself (parsing + persisting rows) finished
    # successfully -- NOT that LLM analysis is done. "analyzing" is reserved
    # for a future background analyze-pipeline task that doesn't exist yet.
    batch.status = "done"
    db.commit()
    db.refresh(batch)
    return batch
