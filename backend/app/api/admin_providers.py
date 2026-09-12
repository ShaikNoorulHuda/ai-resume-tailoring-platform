from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import require_role
from app.core.provider_settings import get_or_create
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.provider_settings import ProviderSettings
from app.models.usage_event import UsageEvent
from app.models.user import UserRole

router = APIRouter()

_PROVIDERS = [("adzuna", "job"), ("anthropic", "llm")]


def _connected(provider_id: str) -> bool:
    if provider_id == "adzuna":
        return bool(settings.ADZUNA_APP_ID) and bool(settings.ADZUNA_APP_KEY)
    if provider_id == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY)
    return False


def _effective_config(row: ProviderSettings) -> dict | None:
    if row.kind != "llm":
        return None
    config = dict(row.config or {})
    config["model"] = config.get("model") or settings.ANTHROPIC_MODEL
    return config


def _provider_row(db: Session, row: ProviderSettings) -> dict:
    since = utcnow() - timedelta(hours=24)

    # Count requests in the 24h window
    request_count = (
        db.scalar(
            select(func.count(UsageEvent.id)).where(
                UsageEvent.provider == row.id, UsageEvent.created_at >= since
            )
        )
        or 0
    )

    # Count errors in the 24h window
    error_count = (
        db.scalar(
            select(func.count(UsageEvent.id)).where(
                UsageEvent.provider == row.id,
                UsageEvent.created_at >= since,
                UsageEvent.success.is_(False),
            )
        )
        or 0
    )

    # Get the most recent successful event (unbounded by time)
    last_success = db.scalar(
        select(UsageEvent)
        .where(UsageEvent.provider == row.id, UsageEvent.success.is_(True))
        .order_by(UsageEvent.created_at.desc())
        .limit(1)
    )

    # Get the most recent failed event (unbounded by time)
    last_error = db.scalar(
        select(UsageEvent)
        .where(UsageEvent.provider == row.id, UsageEvent.success.is_(False))
        .order_by(UsageEvent.created_at.desc())
        .limit(1)
    )

    return {
        "id": row.id,
        "kind": row.kind,
        "enabled": row.enabled,
        "connected": _connected(row.id),
        "config": _effective_config(row),
        "request_count_24h": request_count,
        "error_count_24h": error_count,
        "last_success_at": last_success.created_at.isoformat() if last_success else None,
        "last_error": (last_error.meta or {}).get("error") if last_error else None,
        "last_error_at": last_error.created_at.isoformat() if last_error else None,
    }


@router.get("", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_providers(db: Session = Depends(get_db)):
    rows = [get_or_create(db, pid, kind) for pid, kind in _PROVIDERS]
    db.commit()
    return {"data": [_provider_row(db, row) for row in rows], "error": None}
