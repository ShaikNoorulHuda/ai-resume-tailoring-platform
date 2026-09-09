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
    """Adds a UsageEvent to the session — does NOT commit. The caller's
    existing transaction (the route's own db.commit()) persists it, same
    convention as app/core/job_dedup.py. Callers must wrap this call in
    try/except: a bug here (e.g. a non-JSON-serializable `meta`) must
    never surface as a 500 on the caller's real request."""
    event = UsageEvent(user_id=user_id, event_type=event_type, provider=provider, success=success, meta=meta)
    db.add(event)
    return event
