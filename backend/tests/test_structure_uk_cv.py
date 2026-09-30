"""A UK-format CV exported from Word: "PERSONAL PROFILE" summary heading,
bracketed date ranges after a tab, no blank lines between entries, and
projects whose titles carry no year and whose bullets lost their glyphs
(Word list bullets don't survive text extraction)."""

from app.core.resume_text import split_bullets, split_project
from app.services.resume_parser.structure import extract_projects, structure_resume

UK_CV = """JANE DOE
Data Scientist
Aberdeen, UK  |  jane@example.com  |  +44 7000 000000
PERSONAL PROFILE
Machine learning professional with 3+ years of experience in Python and NLP.
KEY SKILLS
Programming: Python, SQL
PROFESSIONAL EXPERIENCE
Customer Experience Analyst  –  Acme Energy, Scotland, UK\t[Sep 2024] – [Present]
Analyse operational and service data to identify trends.
Support SLA-driven processes through accurate reporting.
Data Engineer  –  Widget Labs Ltd, USA\t[2020] – [2024]
Developed and evaluated NLP models using Python.
Worked with structured and unstructured data pipelines.
EDUCATION
MSc Data Science  –  University of Aberdeen\t[2024] – [2025]
Focused on machine learning and NLP.
KEY PROJECTS
Predicting Hospital Length of Stay Using Tabular and Text-Based Models
Built and evaluated machine learning models on clinical data.
Conducted comparative analysis using BioBERT embeddings.
AI Virtual Mouse Using OpenCV
Developed a computer vision–based system for gesture recognition.
Followed structured development, debugging, and documentation practices.
Algorithmic Trading Strategies Using Machine Learning (Group Project)
Implemented predictive models using historical financial data.
SOFT SKILLS
Communication — presents data findings clearly.
"""


def test_personal_profile_heading_is_the_summary():
    profile, provenance = structure_resume(UK_CV)
    assert profile["summary"] == "Machine learning professional with 3+ years of experience in Python and NLP."
    assert provenance["summary"] == "explicit"


def test_bracketed_date_ranges_split_jobs_and_fill_dates():
    profile, _ = structure_resume(UK_CV)
    jobs = profile["experience"]
    assert [(j["title"], j["company"], j["start_date"], j["end_date"]) for j in jobs] == [
        ("Customer Experience Analyst", "Acme Energy, Scotland, UK", "Sep 2024", "Present"),
        ("Data Engineer", "Widget Labs Ltd, USA", "2020", "2024"),
    ]
    assert split_bullets(jobs[0]["description"]) == [
        "Analyse operational and service data to identify trends.",
        "Support SLA-driven processes through accurate reporting.",
    ]
    assert split_bullets(jobs[1]["description"]) == [
        "Developed and evaluated NLP models using Python.",
        "Worked with structured and unstructured data pipelines.",
    ]


def test_bracketed_education_header_splits_degree_and_institution():
    profile, _ = structure_resume(UK_CV)
    (edu,) = profile["education"]
    assert (edu["degree"], edu["institution"], edu["start_date"], edu["end_date"]) == (
        "MSc Data Science", "University of Aberdeen", "2024", "2025",
    )
    assert edu["description"] == "Focused on machine learning and NLP."


def test_projects_without_years_or_glyphs_group_under_their_titles():
    profile, _ = structure_resume(UK_CV)
    projects = [split_project(p) for p in profile["projects"]]
    assert projects == [
        ("Predicting Hospital Length of Stay Using Tabular and Text-Based Models", [
            "Built and evaluated machine learning models on clinical data.",
            "Conducted comparative analysis using BioBERT embeddings.",
        ]),
        ("AI Virtual Mouse Using OpenCV", [
            "Developed a computer vision–based system for gesture recognition.",
            "Followed structured development, debugging, and documentation practices.",
        ]),
        ("Algorithmic Trading Strategies Using Machine Learning (Group Project)", [
            "Implemented predictive models using historical financial data.",
        ]),
    ]


def test_parenthesised_date_ranges_are_read_too():
    profile, _ = structure_resume(
        "JANE\nEXPERIENCE\nData Engineer - Widget Labs (Jan 2021) – (Mar 2023)\nBuilt pipelines.\n"
    )
    (job,) = profile["experience"]
    assert (job["title"], job["company"], job["start_date"], job["end_date"]) == (
        "Data Engineer", "Widget Labs", "Jan 2021", "Mar 2023",
    )


def test_projects_that_are_one_liners_stay_one_per_line():
    # No title/bullet structure (every line is a full sentence): keep the old flat behaviour.
    items, _ = extract_projects({"projects": "Built a chatbot.\nWrote a recipe site.\nMade a game."})
    assert items == ["Built a chatbot.", "Wrote a recipe site.", "Made a game."]


def test_a_wrapped_bullet_is_not_mistaken_for_a_project_title():
    block = (
        "Chatbot Platform\n"
        "Built a retrieval pipeline for the support\n"
        "team using embeddings.\n"
        "Recipe Site\n"
        "Wrote the frontend.\n"
    )
    items, _ = extract_projects({"projects": block})
    assert [split_project(p)[0] for p in items] == ["Chatbot Platform", "Recipe Site"]
