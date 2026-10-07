from datetime import timedelta
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.job_provider import AdzunaProvider
from app.core.llm_provider import AnthropicProvider, build_ollama_provider
from app.core.provider_settings import (
    KNOWN_PROVIDERS,
    active_job_provider_id,
    active_llm_provider_id,
    get_or_create,
)
from app.core.timeutil import utcnow
from app.core.usage_tracking import record_event
from app.database import get_db
from app.models.audit import AuditLog
from app.models.provider_settings import ProviderSettings
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole
from app.schemas.job import JobSearchParams
from app.schemas.provider import AdminProviderUpdate

router = APIRouter()

_PROVIDERS = list(KNOWN_PROVIDERS.items())
_CONFIG_FIELDS = ("model", "temperature", "max_tokens_cap", "retry_count", "timeout_seconds")
# The demo providers are deterministic stubs with nothing to tune.
_CONFIGURABLE = {"anthropic", "ollama"}


def _connected(provider_id: str) -> bool:
    """Whether the provider has what it needs to make a call. For Ollama
    that's only a base URL -- whether the server is actually up is what the
    Test button is for."""
    if provider_id == "adzuna":
        return bool(settings.ADZUNA_APP_ID) and bool(settings.ADZUNA_APP_KEY)
    if provider_id == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY)
    if provider_id == "ollama":
        return bool(settings.OLLAMA_BASE_URL)
    return provider_id in ("demo-ai", "demo-jobs")


def _is_active(provider_id: str) -> bool:
    return provider_id in (active_llm_provider_id(), active_job_provider_id())


def _effective_config(row: ProviderSettings) -> dict | None:
    if row.id not in _CONFIGURABLE:
        return None
    config = dict(row.config or {})
    if row.id == "ollama":
        config["model"] = config.get("model") or settings.OLLAMA_MODEL
        if config.get("temperature") is None:
            config["temperature"] = settings.OLLAMA_TEMPERATURE
    else:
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
        "active": _is_active(row.id),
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


@router.patch(
    "/{provider_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def update_provider(
    provider_id: str,
    payload: AdminProviderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = next((kind for pid, kind in _PROVIDERS if pid == provider_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    row = get_or_create(db, provider_id, match)

    changes: dict[str, dict[str, object]] = {}
    if payload.enabled is not None and payload.enabled != row.enabled:
        changes["enabled"] = {"from": row.enabled, "to": payload.enabled}
        row.enabled = payload.enabled

    if row.id in _CONFIGURABLE:
        config = dict(row.config or {})
        for field in _CONFIG_FIELDS:
            value = getattr(payload, field)
            if value is not None and config.get(field) != value:
                changes[field] = {"from": config.get(field), "to": value}
                config[field] = value
        if any(f in changes for f in _CONFIG_FIELDS):
            row.config = config

    row.updated_by_user_id = current_user.id
    if changes:
        db.add(
            AuditLog(
                user_id=current_user.id, action="admin_provider_update", target_type="provider",
                target_id=provider_id, meta=changes,
            )
        )
    db.commit()
    return {"data": _provider_row(db, row), "error": None}


@router.post(
    "/{provider_id}/test",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
async def test_provider(
    provider_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Fires one real, minimal request at the named provider so an admin
    can check connectivity/credentials before flipping `enabled` back on.
    Deliberately does NOT depend on get_job_provider/get_llm_provider —
    both enforce provider_settings.enabled via require_enabled, which would
    make it impossible to test the one case an admin most needs to test: a
    provider they just disabled. Constructs the named provider directly
    instead, duplicating the couple of lines those dependency functions use
    internally (see app/core/job_provider.py, app/core/llm_provider.py)
    rather than adding an `ignore_enabled` escape hatch to the real
    dependencies that production request-handling code could accidentally
    pass too. Any provider can be tested, not only the env-selected one."""
    match = next((kind for pid, kind in _PROVIDERS if pid == provider_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    row = get_or_create(db, provider_id, match)

    start = time.monotonic()
    error: str | None = None
    try:
        if provider_id == "adzuna":
            provider = AdzunaProvider(app_id=settings.ADZUNA_APP_ID or "", app_key=settings.ADZUNA_APP_KEY or "")
            await provider.search(JobSearchParams(keywords="test", results_per_page=1))
        elif provider_id == "demo-jobs":
            from app.core.demo_providers import DemoJobProvider

            await DemoJobProvider().search(JobSearchParams(keywords="test", results_per_page=1))
        elif provider_id == "demo-ai":
            from app.core.demo_providers import DemoLLMProvider

            await DemoLLMProvider().complete(system="Reply with one word.", user="Say hi.", max_tokens=8)
        elif provider_id == "ollama":
            ollama = build_ollama_provider(row.config or {})
            try:
                await ollama.complete(system="Reply with one word.", user="Say hi.", max_tokens=8)
            finally:
                await ollama.aclose()
        else:
            config = _effective_config(row) or {}
            provider = AnthropicProvider(
                api_key=settings.ANTHROPIC_API_KEY or "",
                model=config.get("model"),
                temperature=config.get("temperature"),
                max_tokens_cap=config.get("max_tokens_cap"),
                retry_count=config.get("retry_count") or 0,
                timeout_seconds=config.get("timeout_seconds"),
            )
            await provider.complete(system="Reply with one word.", user="Say hi.", max_tokens=8)
    except Exception as exc:  # noqa: BLE001 -- this endpoint's whole purpose
        # is to report ANY provider-call failure (JobProviderError, or a raw
        # SDK/network exception surfaced unwrapped by AnthropicProvider.
        # complete()) in the response body, not let it propagate into a 500.
        error = str(exc)[:500]
    latency_ms = int((time.monotonic() - start) * 1000)

    try:
        record_event(
            db, user_id=current_user.id, event_type="provider_test", provider=provider_id,
            success=error is None, meta={"latency_ms": latency_ms, "error": error},
        )
        db.commit()
    except Exception:
        db.rollback()

    return {"data": {"success": error is None, "latency_ms": latency_ms, "error": error}, "error": None}
