from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin_providers import _provider_row
from app.core.admin_analytics import rate_series, since_for_window, sum_meta_field, time_series, top_n_by_meta_field
from app.core.deps import require_role
from app.core.provider_settings import KNOWN_PROVIDERS, active_job_provider_id, active_llm_provider_id, get_or_create
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.job import Job
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole

router = APIRouter()

_ALLOWED_WINDOWS = (7, 30, 90)
_AUDIT_PAGE_SIZE = 25


def _validate_window(window: int = Query(default=30)) -> int:
    """`window` is deliberately validated by hand rather than declared as
    `Literal[7, 30, 90]` on the path-operation parameter itself: on this
    repo's pinned fastapi==0.115.0 / pydantic==2.13.4 pairing, a query
    parameter (always a raw string on the wire) typed as `Literal[int, ...]`
    is validated in "strict" mode and rejects a well-formed "?window=30" --
    proven with a minimal repro against this exact environment -- so a
    plain `int` Query with an explicit allowlist check is used instead."""
    if window not in _ALLOWED_WINDOWS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"window must be one of {_ALLOWED_WINDOWS}",
        )
    return window


def _count(db: Session, model, *where) -> int:
    """Small shared helper — every count in this route follows the same
    `select(func.count()).select_from(model).where(...)` shape (matching
    `admin.py`'s `_is_last_active_admin` and `admin_providers.py`'s count
    queries; this codebase never uses the legacy `Session.query()` API),
    so it's factored out once rather than repeated 5 times."""
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return db.scalar(stmt)


@router.get("/overview", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_overview(window: int = Depends(_validate_window), db: Session = Depends(get_db)):
    now = utcnow()
    since = since_for_window(window, now)

    total_users = _count(db, User)
    active_users = _count(db, User, User.last_login_at >= since)
    new_users = _count(db, User, User.created_at >= since)
    resume_uploads = _count(db, Resume, Resume.uploaded_at >= since)
    resumes_generated = _count(db, ResumeVersion, ResumeVersion.created_at >= since)

    window_events = db.scalars(select(UsageEvent).where(UsageEvent.created_at >= since)).all()
    job_search_events = [e for e in window_events if e.event_type == "job_search"]
    successful_job_search_metas = [e.meta for e in job_search_events if e.success]

    jobs_searched = len(job_search_events)
    jobs_returned = sum_meta_field(successful_job_search_metas, "result_count")
    jobs_exported = sum(1 for e in window_events if e.event_type == "job_export" and e.success)
    llm_usage = sum(1 for e in window_events if e.event_type == "llm_request")
    api_usage = len(window_events)
    errors = sum(1 for e in window_events if not e.success)

    # Only the env-selected providers: the overview is about what's serving
    # traffic now. The Providers page lists every one.
    providers = []
    for provider_id in (active_job_provider_id(), active_llm_provider_id()):
        row = get_or_create(db, provider_id, KNOWN_PROVIDERS[provider_id])
        full_row = _provider_row(db, row)
        providers.append({
            "id": full_row["id"],
            "enabled": full_row["enabled"],
            "connected": full_row["connected"],
            "request_count_24h": full_row["request_count_24h"],
            "error_count_24h": full_row["error_count_24h"],
        })
    db.commit()  # get_or_create's rare self-heal-on-first-use path may have added a row

    return {"data": {
        "window_days": window,
        "total_users": total_users,
        "active_users": active_users,
        "new_users": new_users,
        "resume_uploads": resume_uploads,
        "resumes_generated": resumes_generated,
        "jobs_searched": jobs_searched,
        "jobs_returned": jobs_returned,
        "jobs_exported": jobs_exported,
        "llm_usage": llm_usage,
        "api_usage": api_usage,
        "errors": errors,
        "providers": providers,
    }, "error": None}


@router.get("/analytics", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_analytics(window: int = Depends(_validate_window), db: Session = Depends(get_db)):
    now = utcnow()
    since = since_for_window(window, now)

    new_user_ts = db.scalars(select(User.created_at).where(User.created_at >= since)).all()
    resume_version_ts = db.scalars(select(ResumeVersion.created_at).where(ResumeVersion.created_at >= since)).all()
    job_first_seen_ts = db.scalars(select(Job.first_seen_at).where(Job.first_seen_at >= since)).all()

    window_events = db.scalars(select(UsageEvent).where(UsageEvent.created_at >= since)).all()
    job_search_events = [e for e in window_events if e.event_type == "job_search"]
    llm_events = [e for e in window_events if e.event_type == "llm_request"]

    job_search_ts = [e.created_at for e in job_search_events]
    llm_ts = [e.created_at for e in llm_events]
    all_event_ts = [e.created_at for e in window_events]
    failed_event_ts = [e.created_at for e in window_events if not e.success]

    successful_search_metas = [e.meta for e in job_search_events if e.success]

    source_counts: dict[str, int] = {}
    for e in job_search_events:
        if e.provider:
            source_counts[e.provider] = source_counts.get(e.provider, 0) + 1
    job_sources = [{"label": label, "value": value} for label, value in sorted(source_counts.items(), key=lambda kv: -kv[1])]

    return {"data": {
        "window_days": window,
        "users_over_time": time_series(new_user_ts, window, now),
        "resume_generations": time_series(resume_version_ts, window, now),
        "job_searches": time_series(job_search_ts, window, now),
        "jobs_discovered": time_series(job_first_seen_ts, window, now),
        "most_searched_roles": top_n_by_meta_field(successful_search_metas, "query"),
        "most_searched_locations": top_n_by_meta_field(successful_search_metas, "location"),
        "job_sources": job_sources,
        "ai_usage": time_series(llm_ts, window, now),
        "error_rates": rate_series(all_event_ts, failed_event_ts, window, now),
    }, "error": None}


@router.get("/audit-log", dependencies=[Depends(require_role(UserRole.ADMIN))])
def get_audit_log(
    actor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from_"),
    to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog, User.email).outerjoin(User, AuditLog.user_id == User.id)
    if actor:
        stmt = stmt.where(AuditLog.user_id == actor)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if from_ is not None:
        stmt = stmt.where(AuditLog.created_at >= from_)
    if to is not None:
        # An HTML <input type="date"> submits a bare date (e.g.
        # "2026-02-01"), which parses here as midnight — comparing with
        # `<=` would then exclude the entire selected day. Detected as
        # "a date-only value with no time component" (time() == time.min)
        # and treated as end-of-day inclusive by shifting to the start of
        # the next day with `<` instead. A genuine datetime-with-time
        # value (even one that happens to land exactly on midnight some
        # other way) is intentionally indistinguishable from this and gets
        # the same treatment — there is no wire representation that lets
        # this route tell the two apart.
        if to.time() == time.min:
            stmt = stmt.where(AuditLog.created_at < to + timedelta(days=1))
        else:
            stmt = stmt.where(AuditLog.created_at <= to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    ordered = stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * _AUDIT_PAGE_SIZE).limit(_AUDIT_PAGE_SIZE)
    results = db.execute(ordered).all()

    rows = [{
        "id": log.id,
        "user_id": log.user_id,
        "email": email,
        "action": log.action,
        "target_type": log.target_type,
        "target_id": log.target_id,
        "meta": log.meta,
        "created_at": log.created_at.isoformat(),
    } for log, email in results]

    return {"data": {"rows": rows, "total": total, "page": page, "page_size": _AUDIT_PAGE_SIZE}, "error": None}
