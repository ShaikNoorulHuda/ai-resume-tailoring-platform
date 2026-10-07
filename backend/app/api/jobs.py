import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.application_priority import priority_for_score
from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError, analyze_job_description
from app.core.job_dedup import count_sources_batch, resolve_canonical, resolve_canonical_batch
from app.core.job_export import build_export_workbook
from app.core.job_matching import compute_job_match
from app.core.job_provider import JobProvider, JobProviderError, SUPPORTED_COUNTRIES, get_job_provider
from app.core.job_visibility import is_visible_to, visible_to_user_clause
from app.core import job_search
from app.core.job_search import VALID_EXPERIENCE_LEVELS, VALID_REMOTE_TYPES
from app.core.job_state import hidden_job_ids, state_rows_for_jobs
from app.core.job_upsert import upsert_jobs
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.provider_settings import active_job_provider_id, active_llm_provider_id
from app.core.rate_limit import limiter
from app.core.timeutil import utcnow
from app.core.usage_tracking import record_event
from app.database import get_db
from app.models.job import Job
from app.models.job_state import JobState
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.job import JobSearchParams
from app.schemas.job_export import JobExportRequest

router = APIRouter()

logger = logging.getLogger(__name__)


def _serialize(
    job: Job, source_count: int, job_state: JobState | None = None, overall_score: int | None = None
) -> dict:
    """`job_state` is the caller's full JobState row (or None if it never
    decided/applied) -- not just the bare `state` string -- so this can also
    surface application tracking. `overall_score` is an optional, already-
    computed compute_job_match score (0-100); when a caller has one on hand,
    passing it derives `priority` via the same deterministic bands used by
    application_priority.priority_for_score. No score is ever computed here
    -- callers with nothing to pass simply get `priority: None`."""
    return {
        "id": job.id,
        "source": job.source,
        "external_id": job.external_id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "currency": job.currency,
        "employment_type": job.employment_type,
        "description": job.description,
        "requirements": job.requirements,
        "skills": job.skills,
        "url": job.url,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "remote_type": job.remote_type,
        "experience_level": job.experience_level,
        "source_count": source_count,
        "first_seen_at": job.first_seen_at.isoformat(),
        "last_seen_at": job.last_seen_at.isoformat(),
        "state": job_state.state if job_state else None,
        "application_status": job_state.application_status if job_state else None,
        "applied_at": job_state.applied_at.isoformat() if job_state and job_state.applied_at else None,
        "priority": priority_for_score(overall_score) if overall_score is not None else None,
        "source_type": job.source_type,
        "original_source_label": job.original_source_label,
        "import_batch_id": job.import_batch_id,
        "import_raw": job.import_raw,
    }


def _search_history_meta(
    locations: list[str] | None,
    country: str,
    salary_min: int | None,
    salary_max: int | None,
    job_type: list[str] | None,
    posted_within_days: int | None,
    remote_types: list[str] | None,
    experience_levels: list[str] | None,
    companies: list[str] | None,
    skills: list[str] | None,
    industries: list[str] | None,
) -> dict:
    """Every search_jobs param beyond `query`/`location` (already recorded
    separately, kept as-is for app/core/admin_analytics.py's existing
    top_n_by_meta_field("query") lookups), folded into the same job_search
    UsageEvent so app/api/search_history.py can reconstruct the exact
    request a "re-run" click needs -- no second table duplicating what
    record_event already persists on every search."""
    return {
        "locations": locations or [],
        "country": country,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "job_type": job_type or [],
        "posted_within_days": posted_within_days,
        "remote_types": remote_types or [],
        "experience_levels": experience_levels or [],
        "companies": companies or [],
        "skills": skills or [],
        "industries": industries or [],
    }


def _overall_score_for(job: Job, resume: "Resume | None", user_profile_dict: dict) -> int | None:
    """Same guard `export_jobs` already uses for its per-job match_results
    dict (job.analysis is not None and resume is not None) -- compute_job_match
    is a pure, cheap computation over already-analyzed data (no LLM/network
    call), so calling it per-job here costs ordinary CPU work, not a second
    round of external-provider cost the route-level rate limiters exist to
    protect against. Returns None (never a fabricated/default score) when
    either guard fails -- an unanalyzed job or a resume-less caller simply
    gets `priority: None` from `_serialize`, same as before this fix."""
    if job.analysis is None or resume is None:
        return None
    return compute_job_match(resume.structured_profile or {}, user_profile_dict, job, job.analysis)["overall_score"]


def _collapse_and_serialize(db: Session, current_user: User, jobs: list[Job]) -> list[dict]:
    """Shared canonical-resolution + hidden-exclusion + serialization tail.
    Used by both the provider-backed search path below and the
    import_batch_id bypass path — same collapse/hide/state/source-count
    logic either way, just fed a different starting job list, so the two
    paths can't silently drift apart on things like hidden-job filtering.

    Takes the full `current_user` (not just its id) so it can also thread a
    per-job `overall_score` into `_serialize` -- the same
    `compute_job_match` call `export_jobs` already makes per-job, guarded
    the same way, so a job's priority badge is available anywhere this
    shared tail is used, not just in the Excel export."""
    user_id = current_user.id
    hidden_ids = hidden_job_ids(db, user_id)
    resolved_by_job_id = resolve_canonical_batch(db, jobs)
    canonical_jobs: list[Job] = []
    seen_ids: set[str] = set()
    for job in jobs:
        canonical = resolved_by_job_id[job.id]
        if canonical.id in hidden_ids:
            continue
        if canonical.id not in seen_ids:
            seen_ids.add(canonical.id)
            canonical_jobs.append(canonical)

    state_rows = state_rows_for_jobs(db, user_id, [job.id for job in canonical_jobs])
    source_counts = count_sources_batch(db, [job.id for job in canonical_jobs], viewer_user_id=user_id)
    resume = current_user.resume
    user_profile_dict = _user_profile_dict(current_user.profile)
    return [
        _serialize(
            job, source_counts[job.id], state_rows.get(job.id), _overall_score_for(job, resume, user_profile_dict)
        )
        for job in canonical_jobs
    ]


@router.get("/search")
@limiter.limit("10/minute")
async def search_jobs(
    request: Request,
    keywords: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=200),
    locations: list[str] | None = Query(None),
    country: str = "gb",
    salary_min: int | None = None,
    salary_max: int | None = None,
    job_type: list[str] | None = Query(None),
    posted_within_days: int | None = None,
    remote_types: list[str] | None = Query(None),
    experience_levels: list[str] | None = Query(None),
    companies: list[str] | None = Query(None),
    skills: list[str] | None = Query(None),
    industries: list[str] | None = Query(None),
    import_batch_id: str | None = None,
    page: int = 1,
    results_per_page: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: JobProvider = Depends(get_job_provider),
):
    if country not in SUPPORTED_COUNTRIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported country: {country}")
    if remote_types and not set(remote_types) <= VALID_REMOTE_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported remote_types: {remote_types}")
    if experience_levels and not set(experience_levels) <= VALID_EXPERIENCE_LEVELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported experience_levels: {experience_levels}"
        )

    if import_batch_id is not None:
        # Imported-jobs view (the batch-detail page): these rows are
        # already in our DB, privately owned by the importing user — never
        # fetched from Adzuna, so the provider call is skipped entirely.
        # Privacy-critical: scoped by import_batch_id AND
        # imported_by_user_id == current_user.id TOGETHER. Never trust the
        # batch id alone — a guessed/leaked id must never surface another
        # user's private import (see visible_to_user_clause/is_visible_to
        # in job_visibility.py for the same rule applied elsewhere).
        jobs = list(
            db.scalars(
                select(Job).where(
                    Job.import_batch_id == import_batch_id,
                    Job.imported_by_user_id == current_user.id,
                )
            ).all()
        )
        serialized_jobs = _collapse_and_serialize(db, current_user, jobs)
        return {
            "data": {"jobs": serialized_jobs, "total_results": len(serialized_jobs), "page": 1},
            "error": None,
        }

    params = JobSearchParams(
        keywords=keywords,
        location=location,
        locations=locations,
        country=country,
        salary_min=salary_min,
        salary_max=salary_max,
        job_type=job_type,
        posted_within_days=posted_within_days,
        remote_types=remote_types,
        experience_levels=experience_levels,
        companies=companies,
        skills=skills,
        industries=industries,
        page=page,
        results_per_page=results_per_page,
    )

    try:
        result = await job_search.search(provider, params)
    except JobProviderError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="job_search", provider=active_job_provider_id(),
                success=False,
                meta={
                    "result_count": 0, "query": keywords, "location": location, "error": str(exc)[:500],
                    **_search_history_meta(
                        locations, country, salary_min, salary_max, job_type, posted_within_days,
                        remote_types, experience_levels, companies, skills, industries,
                    ),
                },
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed job search", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jobs = upsert_jobs(db, result.jobs)
    job_ids_in_order = [job.id for job in jobs]  # captured while jobs is still fresh, before the commit below

    # record_event stays right after upsert_jobs (not after the dedup work
    # below) so a search is still counted even if something downstream
    # raises -- matching this route's original telemetry-first ordering.
    try:
        record_event(
            db, user_id=current_user.id, event_type="job_search", provider=active_job_provider_id(),
            success=True,
            meta={
                "result_count": len(result.jobs), "query": keywords, "location": location,
                **_search_history_meta(
                    locations, country, salary_min, salary_max, job_type, posted_within_days,
                    remote_types, experience_levels, companies, skills, industries,
                ),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful job search", exc_info=True)

    # record_event's commit just expired every entry in `jobs` -- one
    # IN-clause re-fetch (still O(1), not O(N)) reloads them fresh so the
    # dedup work below doesn't pay one implicit per-instance refresh
    # SELECT per job the moment it touches an expired attribute. Reordered
    # into `job_ids_in_order` since a plain IN-clause fetch doesn't
    # preserve input order and first-appearance dedup below depends on it.
    jobs_by_id = {job.id: job for job in db.scalars(select(Job).where(Job.id.in_(job_ids_in_order))).all()}
    jobs = [jobs_by_id[job_id] for job_id in job_ids_in_order if job_id in jobs_by_id]

    # Resolve every result to its canonical job and collapse to unique
    # canonicals, preserving first-appearance order — a page can otherwise
    # show the same canonical job twice if two of its duplicates both
    # appear in one search's raw results. total_results/page stay Adzuna's
    # own corpus-wide numbers, unaffected by this display-level collapse.
    # Hidden exclusion is scoped to current_user only — another user's
    # search over the same shared `jobs` table is unaffected.
    serialized_jobs = _collapse_and_serialize(db, current_user, jobs)

    return {
        "data": {
            "jobs": serialized_jobs,
            "total_results": result.total_results,
            "page": result.page,
        },
        "error": None,
    }


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _user_profile_dict(profile: UserProfile | None) -> dict:
    if profile is None:
        return {
            "remote_preference": None, "preferred_cities": [], "preferred_countries": [],
            "salary_min": None, "salary_currency": None,
        }
    return {
        "remote_preference": profile.remote_preference,
        "preferred_cities": profile.preferred_cities or [],
        "preferred_countries": profile.preferred_countries or [],
        "salary_min": profile.salary_min,
        "salary_currency": profile.salary_currency,
    }


@router.get("/{job_id}/match")
@limiter.limit("10/minute")
async def match_job(
    request: Request,
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not is_visible_to(job, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    job = resolve_canonical(db, job)

    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    if job.analysis is None:
        # Resolved lazily, not as an eager `Depends(get_llm_provider)` --
        # this branch is the only path in this route that actually needs
        # the LLM. An eager Depends() would make get_llm_provider's
        # ProviderDisabledError block every request for an
        # already-analyzed job too, even though those never call the LLM.
        llm: LLMProvider = get_llm_provider(db)
        start = time.monotonic()
        try:
            analysis = await analyze_job_description(llm, job.description)
        except JdAnalysisError as exc:
            try:
                record_event(
                    db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                    success=False, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": str(exc)[:500]},
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.warning("usage_tracking.record_event failed for a failed job match analysis", exc_info=True)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                success=True, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": None},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a successful job match analysis", exc_info=True)

        job.analysis = analysis
        job.analyzed_at = utcnow()
        job.skills = _dedupe(analysis["required_skills"] + analysis["preferred_skills"] + analysis["technologies"])
        job.requirements = _dedupe(
            analysis["qualifications"] + analysis["experience_requirements"] + analysis["education_requirements"]
        )
        db.commit()
        db.refresh(job)

    result = compute_job_match(
        resume.structured_profile or {}, _user_profile_dict(current_user.profile), job, job.analysis
    )
    return {"data": result, "error": None}


@router.post("/export", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def export_jobs(
    request: Request,
    payload: JobExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Resolve every requested id to its canonical job and collapse to
    # unique canonicals, preserving first-appearance order -- same
    # resolve_canonical step every other job route takes before acting on
    # a job id (search_jobs, match_job, job_states.py's get_job_detail/
    # put_job_state/delete_job_state), so exporting a duplicate's id
    # exports the canonical (fully-populated) row instead of the
    # duplicate stub, and a repeated id in the request produces one row.
    # Apply the same import-privacy guard as match_job/get_job_detail/
    # put_job_state/delete_job_state: a job privately imported by another
    # user is excluded here, in the same IN-clause query (no extra query,
    # see test_export_query_count_does_not_scale_with_job_id_count), so it
    # is treated exactly like a nonexistent id below -- silently dropped
    # from the export, not a 404/500 for the whole request -- and never
    # reaches match computation or the workbook.
    found_by_id: dict[str, Job] = {}
    if payload.job_ids:
        rows = db.execute(
            select(Job).where(Job.id.in_(set(payload.job_ids)), visible_to_user_clause(current_user.id))
        ).scalars().all()
        found_by_id = {row.id: row for row in rows}
    resolved_by_job_id = resolve_canonical_batch(db, list(found_by_id.values()))

    jobs: list[Job] = []
    seen_ids: set[str] = set()
    for job_id in payload.job_ids:
        job = found_by_id.get(job_id)
        if job is None:
            continue
        canonical = resolved_by_job_id[job.id]
        if canonical.id not in seen_ids:
            seen_ids.add(canonical.id)
            jobs.append(canonical)
    if not jobs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="None of the requested jobs were found")

    resume = current_user.resume
    match_results: dict[str, dict | None] = {}
    for job in jobs:
        if job.analysis is not None and resume is not None:
            match_results[job.id] = compute_job_match(
                resume.structured_profile or {}, _user_profile_dict(current_user.profile), job, job.analysis
            )
        else:
            match_results[job.id] = None

    state_rows = state_rows_for_jobs(db, current_user.id, [job.id for job in jobs])
    application_statuses = {
        job.id: (state_rows[job.id].application_status if job.id in state_rows else None) for job in jobs
    }

    content = build_export_workbook(
        jobs, match_results, payload.search_criteria, application_statuses=application_statuses
    )

    try:
        record_event(
            db, user_id=current_user.id, event_type="job_export", provider=None,
            success=True, meta={"job_count": len(jobs)},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a job export", exc_info=True)

    filename = f"jobs-export-{utcnow().strftime('%Y-%m-%d')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
