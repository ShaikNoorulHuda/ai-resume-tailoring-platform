from app.services.resume_parser.structure import (
    extract_personal_information,
    extract_skills,
    extract_summary,
    find_sections,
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


def test_find_sections_locates_all_present_headers():
    sections = find_sections(SAMPLE_RESUME)
    assert set(sections.keys()) == {"summary", "experience", "education", "skills"}
    assert "Experienced software engineer" in sections["summary"]
    assert "Senior Engineer" in sections["experience"]


def test_find_sections_returns_empty_dict_when_no_headers_present():
    assert find_sections("Just some plain text with no sections at all.") == {}


def test_find_sections_is_case_insensitive():
    text = "skills\nPython, SQL"
    sections = find_sections(text)
    assert "skills" in sections
    assert sections["skills"] == "Python, SQL"


def test_extract_personal_information_finds_name_and_email():
    sections = find_sections(SAMPLE_RESUME)
    info, provenance = extract_personal_information(SAMPLE_RESUME, sections)
    assert info["name"] == "Jane Doe"
    assert info["email"] == "jane@example.com"
    assert provenance == "explicit"


def test_extract_personal_information_missing_when_nothing_found():
    info, provenance = extract_personal_information("", {})
    assert info == {"name": None, "email": None, "phone": None, "location": None, "links": []}
    assert provenance == "missing"


def test_extract_personal_information_phone_does_not_false_positive_on_date_range():
    # SAMPLE_RESUME's EDUCATION section contains "2016 - 2020" — a bare
    # year range with the same digit-dash-digit shape as a plausible
    # phone number. A too-loose phone regex will misidentify this as a
    # phone number; the field must stay None instead.
    info, _provenance = extract_personal_information(SAMPLE_RESUME, find_sections(SAMPLE_RESUME))
    assert info["phone"] is None


def test_extract_summary_explicit_when_section_present():
    sections = find_sections(SAMPLE_RESUME)
    summary, provenance = extract_summary(sections)
    assert "Experienced software engineer" in summary
    assert provenance == "explicit"


def test_extract_summary_missing_when_section_absent():
    summary, provenance = extract_summary({})
    assert summary is None
    assert provenance == "missing"


def test_extract_skills_populates_tools_bucket():
    sections = find_sections(SAMPLE_RESUME)
    skills, provenance = extract_skills(sections)
    assert set(skills.keys()) == {"programming", "data", "cloud", "ai_ml", "databases", "tools"}
    # a flat comma list is still filed by what each item is
    assert skills["programming"] == ["Python", "SQL"]
    assert skills["cloud"] == ["Docker", "AWS"]
    assert provenance == "inferred"


def test_extract_skills_missing_when_section_absent():
    skills, provenance = extract_skills({})
    assert skills["tools"] == []
    assert provenance == "missing"


def test_extract_skills_splits_on_a_lost_line_break_between_items():
    """A two-column/table-style resume layout can lose a real newline
    during PDF text extraction, leaving a run of several spaces where a
    line break used to be -- e.g. one skill immediately followed by the
    NEXT section's own sub-heading, with no comma between them. Splitting
    only on comma/newline/bullet (the pre-fix behavior) glued them into
    one bogus item like "NumPy   Data & Pipelines", which downstream
    tailoring's fabrication check then rejected as an invented skill the
    moment the LLM output the clean "NumPy" on its own. A run of 2+ spaces
    is the signal: every genuine multi-word skill in real resumes here
    uses a single space between words."""
    sections = {"skills": "Python, NumPy   Data & Pipelines\nSQL, Docker"}
    skills, _ = extract_skills(sections)
    flat = [s for values in skills.values() for s in values]
    assert sorted(flat) == sorted(["Python", "NumPy", "Data & Pipelines", "SQL", "Docker"])
    assert "NumPy" in skills["data"]


def test_extract_skills_uses_bulleted_sub_headings_as_categories():
    sections = {"skills": "Programming & AI Development\n• Python ,R and SQL\n• Machine Learning & Deep Learning\nCloud & Platforms\n• Azure (Databricks, ADF)\n• Snowflake\nVisualisation & Reporting:\n• Power BI, Matplotlib"}
    skills, _ = extract_skills(sections)
    assert skills["programming"] == ["Python", "R and SQL"]
    assert skills["ai_ml"] == ["Machine Learning & Deep Learning"]
    assert skills["cloud"] == ["Azure (Databricks, ADF)"]
    assert skills["databases"] == ["Snowflake"]
    assert skills["tools"] == ["Power BI", "Matplotlib"]
    # sub-headings themselves never become skills
    assert "Cloud & Platforms" not in [s for v in skills.values() for s in v]


def test_extract_skills_reads_label_colon_lines():
    sections = {"skills": "Languages: Python, Java\nDatabases: PostgreSQL, MongoDB"}
    skills, _ = extract_skills(sections)
    assert skills["programming"] == ["Python", "Java"]
    assert skills["databases"] == ["PostgreSQL", "MongoDB"]


def test_find_sections_recognises_career_objective_and_trailing_colon():
    text = "Jane\n\nCAREER OBJECTIVE:\nAI engineer with NLP focus.\n\nWORK EXPERIENCE\nEngineer\nAcme\n2020 - Present\nDid things."
    sections = find_sections(text)
    assert "summary" in sections and "experience" in sections
    assert extract_summary(sections)[0] == "AI engineer with NLP focus."
