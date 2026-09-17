from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.usage_event import UsageEvent
from app.models.user import User

router = APIRouter()

# A page, not the whole table -- this is a "what did I recently search"
# list, not an export. No pagination param yet since nothing has asked
# for one; raise this (or add paging) if that changes.
SEARCH_HISTORY_LIMIT = 50


def _serialize(event: UsageEvent) -> dict:
    """Reconstructs the exact GET /api/jobs/search params a "re-run" needs
    from the same meta dict app/api/jobs.py's search_jobs already writes
    on every search (see _search_history_meta there) -- no separate
    search-history table duplicating what record_event already persists."""
    meta = event.meta or {}
    return {
        "id": event.id,
        "created_at": event.created_at.isoformat(),
        "success": event.success,
        "result_count": meta.get("result_count"),
        "error": meta.get("error"),
        "params": {
            "keywords": meta.get("query") or "",
            "location": meta.get("location") or "",
            "locations": meta.get("locations") or [],
            "country": meta.get("country") or "gb",
            "salary_min": meta.get("salary_min"),
            "salary_max": meta.get("salary_max"),
            "job_type": meta.get("job_type") or [],
            "posted_within_days": meta.get("posted_within_days"),
            "remote_types": meta.get("remote_types") or [],
            "experience_levels": meta.get("experience_levels") or [],
            "companies": meta.get("companies") or [],
            "skills": meta.get("skills") or [],
            "industries": meta.get("industries") or [],
        },
    }


@router.get("")
def list_search_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    events = db.scalars(
        select(UsageEvent)
        .where(UsageEvent.user_id == current_user.id, UsageEvent.event_type == "job_search")
        .order_by(UsageEvent.created_at.desc())
        .limit(SEARCH_HISTORY_LIMIT)
    ).all()
    return {"data": [_serialize(event) for event in events], "error": None}
