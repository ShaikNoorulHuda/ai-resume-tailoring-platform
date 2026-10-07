import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.jd_analysis import JdAnalysisError
from app.core.llm_provider import LLMProvider, get_llm_provider
from app.core.profile_utils import compute_completeness
from app.core.provider_settings import active_llm_provider_id
from app.core.rate_limit import limiter
from app.core.target_career_fit import compute_target_career_fit
from app.core.timeutil import utcnow
from app.core.usage_tracking import record_event
from app.database import get_db
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.profile import ProfileUpdate

logger = logging.getLogger(__name__)

router = APIRouter()

_EMPTY_PROFILE = {
    "phone": None, "location": None, "current_role": None, "target_roles": [],
    "years_experience": None, "industries": [], "skills": {}, "preferred_countries": [],
    "preferred_cities": [], "remote_preference": None, "salary_min": None, "salary_max": None,
    "salary_currency": None, "job_types": [], "work_authorization": None,
    "target_career_fit_score": None, "target_career_fit_computed_at": None,
}


def _serialize(profile: UserProfile | None) -> dict:
    if profile is None:
        return dict(_EMPTY_PROFILE)
    return {
        "phone": profile.phone,
        "location": profile.location,
        "current_role": profile.current_role,
        "target_roles": profile.target_roles or [],
        "years_experience": profile.years_experience,
        "industries": profile.industries or [],
        "skills": profile.skills or {},
        "preferred_countries": profile.preferred_countries or [],
        "preferred_cities": profile.preferred_cities or [],
        "remote_preference": profile.remote_preference,
        "salary_min": profile.salary_min,
        "salary_max": profile.salary_max,
        "salary_currency": profile.salary_currency,
        "job_types": profile.job_types or [],
        "work_authorization": profile.work_authorization,
        "target_career_fit_score": profile.target_career_fit_score,
        "target_career_fit_computed_at": (
            profile.target_career_fit_computed_at.isoformat() if profile.target_career_fit_computed_at else None
        ),
    }


@router.get("")
def get_profile(current_user: User = Depends(get_current_user)):
    data = _serialize(current_user.profile)
    data["completeness"] = compute_completeness(current_user.profile)
    return {"data": data, "error": None}


@router.put("", dependencies=[Depends(require_csrf_header)])
def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = current_user.profile
    if profile is None:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    db.commit()
    db.refresh(profile)

    data = _serialize(profile)
    data["completeness"] = compute_completeness(profile)
    return {"data": data, "error": None}


@router.post("/target-career-fit", dependencies=[Depends(require_csrf_header)])
@limiter.limit("10/minute")
async def compute_and_store_target_career_fit(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
):
    profile = current_user.profile
    if profile is None or not profile.target_roles:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Set a target role in your career profile first")
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload a resume first")

    start = time.monotonic()
    try:
        result = await compute_target_career_fit(llm, resume.structured_profile or {}, profile.target_roles[0])
    except JdAnalysisError as exc:
        try:
            record_event(
                db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
                success=False, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": str(exc)[:500]},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("usage_tracking.record_event failed for a failed target-career-fit analysis", exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    try:
        record_event(
            db, user_id=current_user.id, event_type="llm_request", provider=active_llm_provider_id(),
            success=True, meta={"latency_ms": int((time.monotonic() - start) * 1000), "error": None},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("usage_tracking.record_event failed for a successful target-career-fit analysis", exc_info=True)

    profile.target_career_fit_score = result["score"]
    profile.target_career_fit_computed_at = utcnow()
    db.commit()
    return {"data": {"score": profile.target_career_fit_score, "target_role": profile.target_roles[0]}, "error": None}
