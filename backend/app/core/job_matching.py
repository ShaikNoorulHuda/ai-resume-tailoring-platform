from app.core.matching import ResumeIndex, compute_match
from app.models.job import Job

# The original 7 compute_match categories scaled down ~15% to make room
# for the 2 new job-specific categories below. Sums to 1.0 (tested).
JOB_MATCH_WEIGHTS = {
    "skills": 0.25, "experience": 0.17, "responsibilities": 0.13, "technology": 0.12,
    "education": 0.08, "keywords": 0.04, "ats_compatibility": 0.04,
    "location": 0.10, "salary": 0.07,
}

# A job's salary_max within this fraction of the user's salary_min still
# counts as a partial (50) match rather than a flat miss.
_SALARY_NEAR_FLOOR = 0.85

_REMOTE_ACCEPTING = {"remote", "any"}


def _score_location(job: Job, user_profile: dict) -> float:
    remote_preference = (user_profile.get("remote_preference") or "").strip().lower()
    preferred_cities = [c.lower() for c in (user_profile.get("preferred_cities") or [])]
    preferred_countries = [c.lower() for c in (user_profile.get("preferred_countries") or [])]

    if not remote_preference and not preferred_cities and not preferred_countries:
        return 100.0  # nothing to check -> nothing to violate

    if job.remote_type == "remote" and remote_preference in _REMOTE_ACCEPTING:
        return 100.0

    location_lower = (job.location or "").lower()
    if any(city in location_lower for city in preferred_cities):
        return 100.0
    if any(country in location_lower for country in preferred_countries):
        return 100.0

    return 0.0


def _score_salary(job: Job, user_profile: dict) -> float:
    salary_min = user_profile.get("salary_min")
    if job.salary_max is None or salary_min is None:
        return 100.0  # can't evaluate, don't penalize missing data

    user_currency = user_profile.get("salary_currency")
    if job.currency and user_currency and job.currency != user_currency:
        # Documented limitation: a same-number cross-currency comparison
        # (e.g. £50k vs $50k) would be actively misleading — not solved here.
        return 100.0

    if job.salary_max >= salary_min:
        return 100.0
    if job.salary_max >= salary_min * _SALARY_NEAR_FLOOR:
        return 50.0
    return 0.0


def compute_job_match(
    resume_profile: dict,
    user_profile: dict,
    job: Job,
    jd_analysis: dict,
    index: ResumeIndex | None = None,
    keywords: list[str] | None = None,
) -> dict:
    """Wraps compute_match's 7 categories + requirements breakdown
    unchanged, adding `location`/`salary` on top and recombining with
    JOB_MATCH_WEIGHTS instead of matching.WEIGHTS. `index` and `keywords`
    are passed through to compute_match unchanged."""
    base = compute_match(resume_profile, jd_analysis, index, keywords)

    categories = dict(base["categories"])
    categories["location"] = round(_score_location(job, user_profile))
    categories["salary"] = round(_score_salary(job, user_profile))

    overall_score = round(sum(categories[c] * JOB_MATCH_WEIGHTS[c] for c in JOB_MATCH_WEIGHTS))

    return {"overall_score": overall_score, "categories": categories, "requirements": base["requirements"]}
