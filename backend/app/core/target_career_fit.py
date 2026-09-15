from app.core.jd_analysis import analyze_job_description
from app.core.llm_provider import LLMProvider
from app.core.matching import compute_match

_SYNTHETIC_JD_TEMPLATE = (
    "Typical requirements, responsibilities, and technologies for a {role} role, "
    "in the style of a real job posting. This is a general reference profile, not "
    "a specific job — describe the common skills, experience level, and tools "
    "employers in this field typically expect."
)


async def compute_target_career_fit(llm: LLMProvider, resume_profile: dict, target_role: str) -> dict:
    """Reuses analyze_job_description (against a synthetic, clearly-generic
    prompt, never presented to the user as a real posting) and compute_match
    (the exact function every real JD match uses) -- zero new scoring code.
    Separate from any per-job score; see docs/superpowers/specs/
    2026-09-14-external-job-import-design.md section 7."""
    synthetic_text = _SYNTHETIC_JD_TEMPLATE.format(role=target_role)
    analysis = await analyze_job_description(llm, synthetic_text)
    match = compute_match(resume_profile, analysis)
    return {"score": match["overall_score"], "categories": match["categories"]}
