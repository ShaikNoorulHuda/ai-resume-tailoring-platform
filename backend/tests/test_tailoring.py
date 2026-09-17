from app.core.tailoring import _merge, validate_no_fabrication

SOURCE_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present", "description": "Worked on stuff."},
        {"title": "Junior Engineer", "company": "Beta Corp", "start_date": "2018", "end_date": "2020", "description": "Helped with things."},
    ],
    "projects": ["Built a CLI tool.", "Wrote a blog scraper."],
    "skills": {"programming": ["Python", "Go"], "cloud": ["AWS"], "data": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}


def test_merge_reorders_and_omits_experience_by_index():
    llm_output = {
        "summary": "Backend engineer focused on APIs.",
        "experience_order": [0],
        "experience_descriptions": {"0": "Led API development."},
        "education_order": [0],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert len(merged["experience"]) == 1
    assert merged["experience"][0]["title"] == "Engineer"
    assert merged["experience"][0]["company"] == "Acme"
    assert merged["experience"][0]["description"] == "Led API development."
    assert merged["projects"] == []


def test_merge_reorders_experience_entries():
    llm_output = {
        "summary": SOURCE_PROFILE["summary"],
        "experience_order": [1, 0],
        "experience_descriptions": {},
        "education_order": [0],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert [e["company"] for e in merged["experience"]] == ["Beta Corp", "Acme"]
    # descriptions unchanged when not overridden
    assert merged["experience"][0]["description"] == "Helped with things."


def test_merge_rewrites_project_text_by_index():
    llm_output = {
        "summary": SOURCE_PROFILE["summary"],
        "experience_order": [],
        "experience_descriptions": {},
        "education_order": [],
        "projects_order": [1, 0],
        "projects_descriptions": {"1": "Automated data collection with a scraper."},
        "skills": SOURCE_PROFILE["skills"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert merged["projects"] == ["Automated data collection with a scraper.", "Built a CLI tool."]


def test_merge_locked_fields_always_copied_verbatim_regardless_of_llm_output():
    llm_output = {
        "summary": "New summary",
        "experience_order": [],
        "experience_descriptions": {},
        "education_order": [],
        "projects_order": [],
        "skills": SOURCE_PROFILE["skills"],
        # even if a rogue LLM response includes these keys, _merge never reads them
        "personal_information": {"name": "Someone Else"},
        "certifications": ["Fake Cert"],
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert merged["personal_information"] == SOURCE_PROFILE["personal_information"]
    assert merged["certifications"] == SOURCE_PROFILE["certifications"]
    assert merged["languages"] == SOURCE_PROFILE["languages"]
    assert merged["achievements"] == SOURCE_PROFILE["achievements"]


def test_merge_missing_llm_fields_default_to_empty_or_source():
    merged = _merge(SOURCE_PROFILE, {})
    assert merged["summary"] == SOURCE_PROFILE["summary"]
    assert merged["experience"] == []
    assert merged["education"] == []
    assert merged["projects"] == []
    assert merged["skills"] == SOURCE_PROFILE["skills"]


def test_validate_no_fabrication_passes_clean_merge():
    llm_output = {
        "summary": "Backend engineer focused on APIs.",
        "experience_order": [0],
        "experience_descriptions": {"0": "Led API development."},
        "education_order": [0],
        "projects_order": [0],
        "skills": {"programming": ["Python"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []},
    }
    merged = _merge(SOURCE_PROFILE, llm_output)
    assert validate_no_fabrication(merged, SOURCE_PROFILE) == []


def test_validate_no_fabrication_catches_invented_company():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [0], "education_order": [], "projects_order": [], "skills": {}})
    tailored["experience"][0]["company"] = "MegaCorp International"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("experience entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_date():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [0], "education_order": [], "projects_order": [], "skills": {}})
    tailored["experience"][0]["start_date"] = "1999"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("experience entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_education_institution():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [0], "projects_order": [], "skills": {}})
    tailored["education"][0]["institution"] = "Fictional University"
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("education entry not found in source" in v for v in violations)


def test_validate_no_fabrication_catches_invented_skill():
    tailored = _merge(SOURCE_PROFILE, {
        "experience_order": [], "education_order": [], "projects_order": [],
        "skills": {"programming": ["Python", "Rust"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []},
    })
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("skills not present in source" in v and "Rust" in v for v in violations)


def test_validate_no_fabrication_allows_skill_recategorization():
    # "AWS" moves from cloud to tools — still a source string, just a different category
    tailored = _merge(SOURCE_PROFILE, {
        "experience_order": [], "education_order": [], "projects_order": [],
        "skills": {"programming": ["Python", "Go"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": ["AWS"]},
    })
    assert validate_no_fabrication(tailored, SOURCE_PROFILE) == []


def test_validate_no_fabrication_catches_more_projects_than_source():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [], "projects_order": [0, 1], "skills": {}})
    tailored["projects"].append("A third project that was never in the source.")
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("more project entries than source" in v for v in violations)


def test_validate_no_fabrication_catches_duplicate_experience_indices():
    # experience_order repeats index 0 three times — each entry individually
    # traces back to a real source entry, but the count guard must still catch
    # the amplification (more experience entries than source ever had).
    tailored = _merge(
        SOURCE_PROFILE,
        {"experience_order": [0, 0, 0], "education_order": [], "projects_order": [], "skills": {}},
    )
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("more experience entries than source" in v for v in violations)


def test_validate_no_fabrication_catches_duplicate_education_indices():
    # education_order repeats index 0 twice — source only has one education entry.
    tailored = _merge(
        SOURCE_PROFILE,
        {"experience_order": [], "education_order": [0, 0], "projects_order": [], "skills": {}},
    )
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("more education entries than source" in v for v in violations)


def test_validate_no_fabrication_catches_changed_personal_information():
    tailored = _merge(SOURCE_PROFILE, {"experience_order": [], "education_order": [], "projects_order": [], "skills": {}})
    tailored["personal_information"] = {**tailored["personal_information"], "email": "hacked@example.com"}
    violations = validate_no_fabrication(tailored, SOURCE_PROFILE)
    assert any("personal_information was changed" in v for v in violations)


import pytest

from app.core.llm_provider import LLMProvider
from app.core.tailoring import TailoringError, generate_tailored_profile

VALID_TAILOR_JSON = """{
  "summary": "Backend engineer focused on APIs.",
  "experience_order": [0],
  "experience_descriptions": {"0": "Led API development."},
  "education_order": [0],
  "projects_order": [0],
  "skills": {"programming": ["Python"], "cloud": [], "data": [], "ai_ml": [], "databases": [], "tools": []}
}"""


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: str = VALID_TAILOR_JSON):
        self.response = response
        self.call_count = 0

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.call_count += 1
        return self.response


@pytest.mark.asyncio
async def test_generate_tailored_profile_returns_clean_merged_profile():
    llm = FakeLLMProvider()
    result = await generate_tailored_profile(llm, SOURCE_PROFILE, {"required_skills": ["Python"]})
    assert result["summary"] == "Backend engineer focused on APIs."
    assert result["experience"][0]["description"] == "Led API development."
    assert result["experience"][0]["company"] == "Acme"  # locked field preserved
    assert llm.call_count == 1


@pytest.mark.asyncio
async def test_generate_tailored_profile_strips_markdown_fences():
    llm = FakeLLMProvider(response=f"```json\n{VALID_TAILOR_JSON}\n```")
    result = await generate_tailored_profile(llm, SOURCE_PROFILE, {})
    assert result["summary"] == "Backend engineer focused on APIs."


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_invalid_json():
    llm = FakeLLMProvider(response="not valid json")
    with pytest.raises(TailoringError, match="not valid JSON"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})


@pytest.mark.asyncio
async def test_generate_tailored_profile_wraps_llm_call_failure_as_tailoring_error():
    class BrokenLLMProvider(LLMProvider):
        async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
            raise RuntimeError("connection refused")

    with pytest.raises(TailoringError):
        await generate_tailored_profile(BrokenLLMProvider(), SOURCE_PROFILE, {})


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_non_object_json():
    llm = FakeLLMProvider(response="[1, 2, 3]")
    with pytest.raises(TailoringError, match="not a JSON object"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})


@pytest.mark.asyncio
async def test_generate_tailored_profile_raises_on_fabricated_skill():
    fabricated_json = VALID_TAILOR_JSON.replace('"Python"', '"Python", "Rust"')
    llm = FakeLLMProvider(response=fabricated_json)
    with pytest.raises(TailoringError, match="fabrication check"):
        await generate_tailored_profile(llm, SOURCE_PROFILE, {})
