import json

from app.core.llm_provider import LLMProvider

JD_ANALYSIS_KEYS = [
    "required_skills",
    "preferred_skills",
    "responsibilities",
    "qualifications",
    "experience_requirements",
    "education_requirements",
    "technologies",
    "certifications",
    "keywords",
    "soft_skills",
]

SYSTEM_PROMPT = """You are a job description analyzer. Extract structured information from the job description text the user provides.

Return ONLY a JSON object with exactly these keys, each a list of strings (use an empty list if that category isn't mentioned in the text):
required_skills, preferred_skills, responsibilities, qualifications, experience_requirements, education_requirements, technologies, certifications, keywords, soft_skills

Also include the key "ats_keywords": the 15-30 short keywords an applicant tracking system would scan a CV for, each 1-3 words, in the exact wording the job description uses: tools, languages, frameworks, platforms, methods and technical concepts (e.g. "PyTorch", "model parallelism", "benchmarking", "stakeholder reporting"). No sentences, no generic words ("team", "experience", "strong", "hiring"), no duplicates.

Only include what the job description text actually states. Do not invent or infer content that isn't there. Do not include any text outside the JSON object — no markdown code fences, no explanation, just the raw JSON object."""


class JdAnalysisError(Exception):
    """Raised when the LLM response can't be parsed into a valid analysis."""


async def analyze_job_description(llm: LLMProvider, raw_text: str) -> dict:
    try:
        response = await llm.complete(system=SYSTEM_PROMPT, user=raw_text, max_tokens=2048)
    except Exception as exc:
        raise JdAnalysisError(f"LLM request failed: {exc}") from exc
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise JdAnalysisError(f"LLM response was not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise JdAnalysisError("LLM response was not a JSON object")

    result: dict = {}
    for key in JD_ANALYSIS_KEYS:
        value = parsed.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise JdAnalysisError(f"Field '{key}' must be a list of strings")
        result[key] = value
    # Optional: older providers/fakes don't return it, and app.core.keywords
    # derives keywords from the other fields when it's absent.
    ats = parsed.get("ats_keywords")
    if isinstance(ats, list) and all(isinstance(item, str) for item in ats):
        result["ats_keywords"] = ats
    return result
