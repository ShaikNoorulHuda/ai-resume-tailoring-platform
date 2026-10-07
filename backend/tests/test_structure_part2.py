from app.services.resume_parser.structure import (
    extract_education,
    extract_experience,
    extract_simple_list_section,
    find_sections,
    structure_resume,
)

SAMPLE_RESUME = """Jane Doe
jane@example.com

SUMMARY
Experienced software engineer with 5 years in backend development.

EXPERIENCE
Senior Engineer
Acme Corp
Jan 2020 - Present
Built scalable systems.

EDUCATION
BS Computer Science
State University
2016 - 2020

SKILLS
Python, SQL, Docker, AWS
"""

SAMPLE_WITH_CERTIFICATIONS = """John Smith

CERTIFICATIONS
AWS Certified Solutions Architect
Google Cloud Professional Data Engineer
"""


def test_extract_experience_parses_title_company_dates():
    sections = find_sections(SAMPLE_RESUME)
    entries, provenance = extract_experience(sections)
    assert provenance == "explicit"
    assert len(entries) == 1
    assert entries[0]["title"] == "Senior Engineer"
    assert entries[0]["company"] == "Acme Corp"
    assert entries[0]["start_date"] == "Jan 2020"
    assert entries[0]["end_date"] == "Present"
    assert "Built scalable systems" in entries[0]["description"]


def test_extract_experience_missing_when_no_section():
    entries, provenance = extract_experience({})
    assert entries == []
    assert provenance == "missing"


def test_extract_experience_company_is_none_when_no_dedicated_company_line():
    # A 2-line entry (title, then dates directly — no separate company
    # line, a common real layout) must report company as None, not the
    # date range text itself.
    sections = find_sections("EXPERIENCE\nSenior Engineer\nJan 2020 - Present\n")
    entries, _provenance = extract_experience(sections)
    assert entries[0]["company"] is None
    assert entries[0]["start_date"] == "Jan 2020"


def test_extract_education_parses_degree_institution_dates():
    sections = find_sections(SAMPLE_RESUME)
    entries, provenance = extract_education(sections)
    assert provenance == "explicit"
    assert len(entries) == 1
    assert entries[0]["degree"] == "BS Computer Science"
    assert entries[0]["institution"] == "State University"
    assert entries[0]["start_date"] == "2016"
    assert entries[0]["end_date"] == "2020"


def test_extract_education_missing_when_no_section():
    entries, provenance = extract_education({})
    assert entries == []
    assert provenance == "missing"


def test_extract_education_captures_description_paragraph():
    sections = find_sections("EDUCATION\nMSc Data Science, University of Aberdeen | 2024 - 2025\nFocused on machine learning and NLP, with strong\nemphasis on practical implementation.\n")
    entries, _ = extract_education(sections)
    assert entries[0]["degree"] == "MSc Data Science"
    assert entries[0]["institution"] == "University of Aberdeen"
    assert entries[0]["description"] == "Focused on machine learning and NLP, with strong emphasis on practical implementation."


def test_extract_experience_normalises_bullets_and_joins_wrapped_lines():
    sections = find_sections("EXPERIENCE\nData Engineer - Acme | 2020 - 2024\n• Developed NLP models using Python, supporting data-driven\ndecision systems.\n• Worked with pipelines.\n")
    entries, _ = extract_experience(sections)
    assert entries[0]["description"] == "• Developed NLP models using Python, supporting data-driven decision systems.\n• Worked with pipelines."


def test_extract_soft_skills_splits_two_labelled_items_glued_on_one_line():
    from app.services.resume_parser.structure import extract_soft_skills

    sections = {"soft_skills": "Collaboration: Works with teams to ship solutions. Stakeholder\nManagement: Translates needs into recommendations."}
    items, _ = extract_soft_skills(sections)
    assert items == [
        "Collaboration: Works with teams to ship solutions.",
        "Stakeholder Management: Translates needs into recommendations.",
    ]


def test_extract_simple_list_section_splits_per_line():
    sections = find_sections(SAMPLE_WITH_CERTIFICATIONS)
    items, provenance = extract_simple_list_section(sections, "certifications")
    assert items == ["AWS Certified Solutions Architect", "Google Cloud Professional Data Engineer"]
    assert provenance == "explicit"


def test_extract_simple_list_section_missing_when_absent():
    items, provenance = extract_simple_list_section({}, "projects")
    assert items == []
    assert provenance == "missing"


def test_structure_resume_combines_everything():
    structured_profile, field_provenance = structure_resume(SAMPLE_RESUME)

    assert structured_profile["personal_information"]["name"] == "Jane Doe"
    assert structured_profile["personal_information"]["email"] == "jane@example.com"
    assert "Experienced software engineer" in structured_profile["summary"]
    assert structured_profile["experience"][0]["title"] == "Senior Engineer"
    assert structured_profile["education"][0]["degree"] == "BS Computer Science"
    assert structured_profile["skills"]["programming"] == ["Python", "SQL"]
    assert structured_profile["skills"]["cloud"] == ["Docker", "AWS"]
    assert structured_profile["projects"] == []
    assert structured_profile["certifications"] == []
    assert structured_profile["languages"] == []
    assert structured_profile["achievements"] == []
    assert structured_profile["soft_skills"] == []

    assert field_provenance == {
        "personal_information": "explicit",
        "summary": "explicit",
        "education": "explicit",
        "experience": "explicit",
        "projects": "missing",
        "skills": "inferred",
        "certifications": "missing",
        "languages": "missing",
        "achievements": "missing",
        "soft_skills": "missing",
    }
