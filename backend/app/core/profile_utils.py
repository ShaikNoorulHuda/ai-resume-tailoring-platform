from app.models.profile import UserProfile

_COMPLETENESS_FIELDS = [
    "phone",
    "location",
    "current_role",
    "years_experience",
    "skills",
    "target_roles",
    "industries",
    "preferred_countries",
    "preferred_cities",
    "remote_preference",
    "salary_min",
    "job_types",
]


def compute_completeness(profile: UserProfile | None) -> int:
    if profile is None:
        return 0
    filled = 0
    for field in _COMPLETENESS_FIELDS:
        value = getattr(profile, field, None)
        if value not in (None, "", [], {}):
            filled += 1
    return round(filled / len(_COMPLETENESS_FIELDS) * 100)
