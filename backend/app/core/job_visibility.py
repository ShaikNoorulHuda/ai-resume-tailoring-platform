from sqlalchemy import ColumnElement, or_

from app.models.job import Job


def visible_to_user_clause(user_id: str) -> ColumnElement[bool]:
    """True for every native/global job (imported_by_user_id IS NULL) plus
    any job privately imported by exactly this user. Use as
    `.where(visible_to_user_clause(current_user.id))` on any query over Job
    that a specific user is browsing -- this is the single enforcement
    point for import privacy at the query layer."""
    return or_(Job.imported_by_user_id.is_(None), Job.imported_by_user_id == user_id)


def is_visible_to(job: Job, user_id: str) -> bool:
    """Same rule as visible_to_user_clause, for a single already-fetched
    Job (job detail / match / state routes, which fetch by id first)."""
    return job.imported_by_user_id is None or job.imported_by_user_id == user_id
