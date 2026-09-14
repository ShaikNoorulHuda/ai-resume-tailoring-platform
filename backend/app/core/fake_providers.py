"""Fake JobProvider/LLMProvider implementations used ONLY when
settings.E2E_FAKE_PROVIDERS is true (see get_job_provider/get_llm_provider
in job_provider.py/llm_provider.py) -- gated off by default so this can
never accidentally activate outside an explicit E2E run. Real E2E drives
the actual running app over HTTP (a separate uvicorn process, started by
Playwright's webServer config), so FastAPI's dependency_overrides (used by
the pytest suite's own FakeJobProvider-style fakes) isn't available; this
is the in-process equivalent for that scenario. Deterministic, canned-but-
realistic responses -- no network calls, no real Adzuna/Anthropic usage."""

import json

from app.core.job_provider import JobProvider
from app.core.llm_provider import LLMProvider
from app.schemas.job import JobSearchParams, JobSearchResult, NormalizedJob


class FakeJobProvider(JobProvider):
    async def search(self, params: JobSearchParams) -> JobSearchResult:
        jobs = [
            NormalizedJob(
                external_id="e2e-1", source="adzuna", title="Senior Python Engineer", company="Acme Corp",
                location="London", salary_min=60000, salary_max=85000, currency="GBP",
                employment_type="full_time_permanent",
                description="Build and maintain backend services in Python and FastAPI.",
                requirements=["3+ years Python"], skills=["Python", "FastAPI", "SQL"],
                url="https://example.com/e2e-job-1", remote_type="on_site",
            ),
            NormalizedJob(
                external_id="e2e-2", source="adzuna", title="Data Scientist", company="Globex", location="Remote",
                salary_min=55000, salary_max=75000, currency="GBP", employment_type="full_time_permanent",
                description="Analyze data and build ML models.",
                requirements=["Python", "pandas"], skills=["Python", "Machine Learning"],
                url="https://example.com/e2e-job-2", remote_type="remote",
            ),
        ]
        return JobSearchResult(jobs=jobs, total_results=len(jobs), page=params.page)


_JD_ANALYSIS_RESPONSE = json.dumps({
    "required_skills": ["Python", "SQL"],
    "preferred_skills": ["FastAPI"],
    "responsibilities": ["Build backend services"],
    "qualifications": ["3+ years experience"],
    "experience_requirements": ["3+ years Python"],
    "education_requirements": [],
    "technologies": ["Python", "FastAPI", "SQL"],
    "certifications": [],
    "keywords": ["backend", "python"],
    "soft_skills": ["communication"],
})


class FakeLLMProvider(LLMProvider):
    """Dispatches on the system prompt's own wording (the only signal
    available -- LLMProvider.complete()'s interface has no other way to
    tell jd_analysis.py's caller apart from tailoring.py's) to return a
    shape each caller's own parser expects."""

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        if "resume tailoring assistant" in system.lower():
            return self._tailor_response(user)
        return _JD_ANALYSIS_RESPONSE

    @staticmethod
    def _tailor_response(user_prompt: str) -> str:
        # An identity-mapped "tailor": every field echoes back exactly what
        # tailoring.py's _build_user_prompt sent, so validate_no_fabrication
        # trivially passes (nothing new is invented) -- this fake proves
        # the tailor endpoint's plumbing end-to-end without needing a real
        # LLM to write genuinely-tailored (but still fabrication-free) text.
        original = json.loads(user_prompt)
        experience = original.get("experience") or []
        projects = original.get("projects") or []
        return json.dumps({
            "summary": original.get("summary"),
            "experience_order": [e["index"] for e in experience],
            "experience_descriptions": {},
            "education_order": list(range(original.get("education_count") or 0)),
            "projects_order": [p["index"] for p in projects],
            "projects_descriptions": {},
            "skills": original.get("skills") or {},
        })
