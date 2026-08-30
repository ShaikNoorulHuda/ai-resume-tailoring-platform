from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.profile_utils import compute_completeness
from app.database import get_db
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.profile import ProfileUpdate

router = APIRouter()

_EMPTY_PROFILE = {
    "phone": None, "location": None, "current_role": None, "target_roles": [],
    "years_experience": None, "industries": [], "skills": {}, "preferred_countries": [],
    "preferred_cities": [], "remote_preference": None, "salary_min": None, "salary_max": None,
    "salary_currency": None, "job_types": [], "work_authorization": None,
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
