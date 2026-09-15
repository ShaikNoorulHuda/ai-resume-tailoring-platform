import pytest

from app.core.target_career_fit import compute_target_career_fit


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json
        return json.dumps({
            "required_skills": ["Python", "Machine Learning"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_compute_target_career_fit_reuses_the_existing_matching_engine():
    resume_profile = {"skills": {"Programming": ["Python", "Machine Learning"]}, "experience": [], "education": [], "projects": []}
    result = await compute_target_career_fit(_FakeLLM(), resume_profile, "AI Engineer")
    assert 0 <= result["score"] <= 100
    assert "skills" in result["categories"]
