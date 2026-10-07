"""The parser stores descriptions in the canonical marked form ("• " per
bullet, see resume_text.join_bullets), so bullet boundaries it worked out
from the source survive every later split -- including bullets with no
closing punctuation, which an unmarked line would glue onto the one before."""

from app.core.resume_text import split_bullets, split_project
from app.services.resume_parser.structure import extract_experience, extract_projects, find_sections, structure_resume


def test_glyph_bullets_without_punctuation_stay_separate():
    sections = find_sections("EXPERIENCE\nData Engineer - Acme | 2020 - 2024\n• Built Airflow pipelines\n• Led the dbt migration\n")
    (job,), _ = extract_experience(sections)
    assert split_bullets(job["description"]) == ["Built Airflow pipelines", "Led the dbt migration"]


def test_experience_description_is_stored_marked():
    sections = find_sections("EXPERIENCE\nData Engineer - Acme | 2020 - 2024\n• Built Airflow pipelines\n• Led the dbt migration\n")
    (job,), _ = extract_experience(sections)
    assert job["description"] == "• Built Airflow pipelines\n• Led the dbt migration"


def test_hard_wrapped_pdf_bullet_is_still_joined():
    sections = find_sections(
        "EXPERIENCE\nData Engineer - Acme | 2020 - 2024\n• Developed NLP models using Python, supporting data-driven\ndecision systems.\n• Worked with pipelines.\n"
    )
    (job,), _ = extract_experience(sections)
    assert job["description"] == "• Developed NLP models using Python, supporting data-driven decision systems.\n• Worked with pipelines."


def test_paragraph_lines_make_every_line_its_own_bullet():
    """Word paragraphs never hard-wrap, so a glyph-less, unpunctuated line is
    a separate bullet, not a continuation."""
    text = "EXPERIENCE\nData Engineer - Acme | 2020 - 2024\nBuilt Airflow pipelines\nLed the dbt migration\n"
    (job,), _ = extract_experience(find_sections(text), paragraph_lines=True)
    assert split_bullets(job["description"]) == ["Built Airflow pipelines", "Led the dbt migration"]
    # PDF text (the default) keeps the hard-wrap reading of the same lines.
    (pdf_job,), _ = extract_experience(find_sections(text))
    assert split_bullets(pdf_job["description"]) == ["Built Airflow pipelines Led the dbt migration"]


def test_project_bullets_are_stored_marked():
    items, _ = extract_projects({"projects": "Chatbot | 2024\n• Built the API\n• Wrote the docs\nRecipe Site | 2023\n• Made it"})
    assert items == ["Chatbot | 2024\n• Built the API\n• Wrote the docs", "Recipe Site | 2023\n• Made it"]
    assert [split_project(p) for p in items] == [
        ("Chatbot | 2024", ["Built the API", "Wrote the docs"]),
        ("Recipe Site | 2023", ["Made it"]),
    ]


def test_project_bullets_with_paragraph_lines():
    items, _ = extract_projects({"projects": "Chatbot | 2024\nBuilt the API\nWrote the docs"}, paragraph_lines=True)
    assert split_project(items[0]) == ("Chatbot | 2024", ["Built the API", "Wrote the docs"])


def test_structure_resume_passes_paragraph_lines_through():
    text = "JANE\nEXPERIENCE\nData Engineer - Acme | 2020 - 2024\nBuilt Airflow pipelines\nLed the dbt migration\n"
    profile, _ = structure_resume(text, paragraph_lines=True)
    assert split_bullets(profile["experience"][0]["description"]) == ["Built Airflow pipelines", "Led the dbt migration"]
