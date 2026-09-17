import pytest

from app.config import settings
from app.core.jd_analysis import JD_ANALYSIS_KEYS, JdAnalysisError, analyze_job_description
from app.core.llm_provider import AnthropicProvider, LLMProvider


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str):
        self._response = response

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        return self._response


VALID_JSON = """{
  "required_skills": ["Python", "FastAPI"],
  "preferred_skills": ["Docker"],
  "responsibilities": ["Build APIs"],
  "qualifications": ["3+ years experience"],
  "experience_requirements": ["3+ years"],
  "education_requirements": ["Bachelor's degree"],
  "technologies": ["PostgreSQL"],
  "certifications": [],
  "keywords": ["backend", "API"],
  "soft_skills": ["communication"]
}"""


@pytest.mark.asyncio
async def test_parses_valid_json_response():
    result = await analyze_job_description(FakeLLMProvider(VALID_JSON), "some JD text")
    assert result["required_skills"] == ["Python", "FastAPI"]
    assert set(result.keys()) == set(JD_ANALYSIS_KEYS)


@pytest.mark.asyncio
async def test_strips_markdown_code_fence():
    fenced = f"```json\n{VALID_JSON}\n```"
    result = await analyze_job_description(FakeLLMProvider(fenced), "some JD text")
    assert result["required_skills"] == ["Python", "FastAPI"]


@pytest.mark.asyncio
async def test_raises_on_malformed_json():
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider("not json at all"), "some JD text")


@pytest.mark.asyncio
async def test_raises_when_response_is_a_json_array_not_object():
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider("[1, 2, 3]"), "some JD text")


@pytest.mark.asyncio
async def test_missing_field_defaults_to_empty_list_when_all_others_present():
    # every key except one present, that one omitted entirely
    import json

    payload = json.loads(VALID_JSON)
    del payload["certifications"]
    result = await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")
    assert result["certifications"] == []


@pytest.mark.asyncio
async def test_raises_when_field_is_not_a_list():
    import json

    payload = json.loads(VALID_JSON)
    payload["required_skills"] = "Python"
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")


@pytest.mark.asyncio
async def test_raises_when_list_contains_non_string():
    import json

    payload = json.loads(VALID_JSON)
    payload["required_skills"] = ["Python", 5]
    with pytest.raises(JdAnalysisError):
        await analyze_job_description(FakeLLMProvider(json.dumps(payload)), "some JD text")


@pytest.mark.asyncio
async def test_wraps_llm_call_failure_as_jd_analysis_error():
    class BrokenLLMProvider(LLMProvider):
        async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
            raise RuntimeError("connection refused")

    with pytest.raises(JdAnalysisError):
        await analyze_job_description(BrokenLLMProvider(), "some JD text")


@pytest.mark.skipif(not settings.ANTHROPIC_API_KEY, reason="ANTHROPIC_API_KEY not set — skipping live API test")
@pytest.mark.asyncio
async def test_real_llm_analyzes_a_trivial_job_description():
    provider = AnthropicProvider(api_key=settings.ANTHROPIC_API_KEY, model=settings.ANTHROPIC_MODEL)
    result = await analyze_job_description(
        provider,
        "We are hiring a Senior Python Developer. Requirements: 5+ years of Python experience, "
        "familiarity with FastAPI and PostgreSQL. Bachelor's degree in Computer Science preferred.",
    )
    assert set(result.keys()) == set(JD_ANALYSIS_KEYS)
    assert any("python" in s.lower() for s in result["required_skills"] + result["technologies"])
