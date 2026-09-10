from sqlalchemy.orm import Session

from app.models.usage_event import UsageEvent


def record_event(
    db: Session,
    *,
    user_id: str | None,
    event_type: str,
    provider: str | None = None,
    success: bool = True,
    meta: dict | None = None,
) -> UsageEvent:
    """Adds a UsageEvent to the session — does NOT commit, same
    add-without-committing convention as app/core/job_upsert.py's
    _upsert_one. The caller must commit it immediately, in its own
    try/except, isolated from any other pending change in the session:

        try:
            record_event(db, ...)
            db.commit()
        except Exception:
            db.rollback()
            logger.warning(...)

    Isolation matters, not just the try/except: a tracking-commit failure
    calls db.rollback(), which discards *every* pending change in the
    session, not just this row. If real business state (e.g. jd.analysis)
    were assigned to the session before this block ran, that rollback
    would silently wipe it out too — this exact bug shipped in 4 of the
    9 original call sites and was fixed after the fact (see git history
    around 754be08..4ce5d56). Always call this, and commit it, before
    assigning any other pending change this request cares about."""
    event = UsageEvent(user_id=user_id, event_type=event_type, provider=provider, success=success, meta=meta)
    db.add(event)
    return event
