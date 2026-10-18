"""GET /api/skill-gaps: which one skill, if learned, would move the most of
the caller's saved, applied and pasted jobs into Strong Match or Apply
First. Read-only -- every number is a counterfactual from
app.core.skill_gaps, and nothing here writes to the resume, the profile or
any other row."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.jobs import _user_profile_dict
from app.core.deps import get_current_user
from app.core.job_visibility import is_visible_to
from app.core.rate_limit import limiter
from app.core.skill_gaps import MAX_JOBS, cap_jobs, plan
from app.database import get_db
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.user import User
from app.schemas.skill_gaps import SkillGapsResponse

router = APIRouter()

NO_RESUME_MESSAGE = "Upload or build your resume first"
EMPTY_HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them."


def _jd_updated(jd: JobDescription) -> datetime:
    # JobDescription has no updated_at; analysing it is its last change.
    return jd.analyzed_at or jd.created_at


def _job_fields(job: Job) -> dict:
    return {"location": job.location, "remote_type": job.remote_type, "salary_max": job.salary_max,
            "currency": job.currency}


def _collect(db: Session, user_id: str) -> tuple[list[dict], list[dict]]:
    """(analysed job items, unanalysed entries), the caller's rows only.

    In scope: jobs the caller saved or set an application status on, and
    the caller's own job descriptions. A tracked job is scored on
    Job.analysis (what every other page scores), else on its newest
    analysed linked JobDescription; a JD linked to a tracked job is never
    counted a second time. Both lists carry `updated_at` for cap_jobs."""
    rows = [
        (job, state)
        for job, state in db.execute(
            select(Job, JobState)
            .join(JobState, JobState.job_id == Job.id)
            .where(
                JobState.user_id == user_id,
                or_(JobState.state == "saved", JobState.application_status.isnot(None)),
            )
        ).all()
        if is_visible_to(job, user_id)
    ]
    descriptions = db.scalars(select(JobDescription).where(JobDescription.user_id == user_id)).all()
    tracked_ids = {job.id for job, _ in rows}

    linked: dict[str, JobDescription] = {}
    for jd in descriptions:
        if jd.job_id in tracked_ids and jd.analysis is not None:
            current = linked.get(jd.job_id)
            if current is None or _jd_updated(jd) > _jd_updated(current):
                linked[jd.job_id] = jd

    analysed: list[dict] = []
    unanalysed: list[dict] = []
    for job, state in rows:
        analysis = job.analysis if job.analysis is not None else getattr(linked.get(job.id), "analysis", None)
        if analysis is None:
            unanalysed.append({"id": job.id, "kind": "job", "title": job.title, "analyse_url": f"/jobs/{job.id}",
                               "updated_at": state.updated_at})
            continue
        analysed.append({"id": job.id, "kind": "job", "title": job.title, "company": job.company,
                         "url": f"/jobs/{job.id}", "updated_at": state.updated_at, "analysis": analysis,
                         "job_fields": _job_fields(job)})
    for jd in descriptions:
        if jd.job_id in tracked_ids:
            continue
        if jd.analysis is None:
            unanalysed.append({"id": jd.id, "kind": "jd", "title": jd.title,
                               "analyse_url": f"/job-descriptions/{jd.id}", "updated_at": _jd_updated(jd)})
            continue
        analysed.append({"id": jd.id, "kind": "jd", "title": jd.title, "company": None,
                         "url": f"/job-descriptions/{jd.id}", "updated_at": _jd_updated(jd),
                         "analysis": jd.analysis, "job_fields": None})
    return analysed, unanalysed


@router.get("")
@limiter.limit("10/minute")
def get_skill_gaps(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = current_user.resume
    if resume is None or not resume.structured_profile:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NO_RESUME_MESSAGE)

    analysed, unanalysed = _collect(db, current_user.id)
    kept, capped = cap_jobs(analysed)
    unanalysed_kept, _ = cap_jobs(unanalysed)
    result = plan(resume.structured_profile, _user_profile_dict(current_user.profile), kept)
    payload = SkillGapsResponse(
        jobs_considered=len(kept),
        jobs_unanalysed=[
            {"id": u["id"], "kind": u["kind"], "title": u["title"], "analyse_url": u["analyse_url"]}
            for u in unanalysed_kept
        ],
        capped=capped,
        cap=MAX_JOBS,
        current_bands=result["current_bands"],
        skills=result["skills"],
        path=result["path"],
        hint=EMPTY_HINT if not analysed and not unanalysed else None,
    )
    return {"data": payload.model_dump(by_alias=True), "error": None}
