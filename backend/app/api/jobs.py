from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.job_provider import JobProvider, JobProviderError, SUPPORTED_COUNTRIES, get_job_provider
from app.core.job_upsert import upsert_jobs
from app.core.rate_limit import limiter
from app.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job import JobSearchParams

router = APIRouter()


def _serialize(job: Job) -> dict:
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
        "first_seen_at": job.first_seen_at.isoformat(),
        "last_seen_at": job.last_seen_at.isoformat(),
    }


@router.get("/search")
@limiter.limit("10/minute")
async def search_jobs(
    request: Request,
    keywords: str | None = None,
    location: str | None = None,
    country: str = "gb",
    salary_min: int | None = None,
    salary_max: int | None = None,
    job_type: list[str] | None = Query(None),
    posted_within_days: int | None = None,
    page: int = 1,
    results_per_page: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: JobProvider = Depends(get_job_provider),
):
    if country not in SUPPORTED_COUNTRIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported country: {country}")

    params = JobSearchParams(
        keywords=keywords,
        location=location,
        country=country,
        salary_min=salary_min,
        salary_max=salary_max,
        job_type=job_type,
        posted_within_days=posted_within_days,
        page=page,
        results_per_page=results_per_page,
    )

    try:
        result = await provider.search(params)
    except JobProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    jobs = upsert_jobs(db, result.jobs)
    return {
        "data": {
            "jobs": [_serialize(job) for job in jobs],
            "total_results": result.total_results,
            "page": result.page,
        },
        "error": None,
    }
