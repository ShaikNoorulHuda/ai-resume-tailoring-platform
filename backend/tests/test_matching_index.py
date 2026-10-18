import copy

from app.core.job_matching import compute_job_match
from app.core.keywords import _segment_stems, cv_segments, job_keywords, keyword_coverage
from app.core.matching import compute_match, extend_index, index_resume
from app.models.job import Job

PROFILE = {
    "summary": "Data engineer building batch and streaming pipelines; LLM-based tooling for analysts.",
    "key_skills": ["Python", "Airflow"],
    "experience": [
        {"title": "Data Engineer", "company": "Acme", "start_date": "2019", "end_date": "Present",
         "description": "Built ETL pipelines in Python and Airflow.\nModelled warehouse tables in dbt."},
        {"title": "Analyst", "company": "Beta", "start_date": "2016", "end_date": "2019",
         "description": "Reported KPIs to stakeholders using SQL and Excel."},
    ],
    "education": [{"degree": "BSc Computer Science", "institution": "Leeds"}],
    "projects": ["Churn model | Trained gradient boosting on 2M rows"],
    "skills": {
        "programming": ["Python", "R and SQL"], "data": ["Airflow", "dbt"],
        "cloud": ["AWS (Glue, Athena)"], "ai_ml": ["Generative AI (LLMs, RAG)"], "databases": ["PostgreSQL"], "tools": [],
    },
    "certifications": ["AWS Certified Data Engineer"], "achievements": [], "soft_skills": ["Mentoring"],
    "languages": ["English"],
    "skill_evidence": {"e0": {"skills": ["Airflow"], "notes": ["Tracked experiments in MLflow"]}},
}

ANALYSES = [
    {
        "required_skills": ["Python", "Kubernetes", "hands-on experience with vLLM, SGLang or TGI"],
        "preferred_skills": ["Terraform"], "technologies": ["Docker", "AWS"],
        "responsibilities": ["Build data pipelines", "Mentor junior engineers"],
        "experience_requirements": ["3+ years of data engineering"],
        "education_requirements": ["Bachelor's degree in Computer Science"],
        "keywords": ["pipelines", "LLMs"], "ats_keywords": ["Airflow", "Kubernetes"],
    },
    {"required_skills": ["SQL"], "preferred_skills": [], "technologies": [], "responsibilities": [],
     "experience_requirements": [], "education_requirements": [], "keywords": []},
    {"required_skills": [], "preferred_skills": [], "technologies": ["k8s"], "responsibilities": [],
     "experience_requirements": [], "education_requirements": ["PhD in Physics"], "keywords": ["NLP"]},
    {},
]


def _segment_multiset(index) -> list[tuple[str, ...]]:
    return sorted(tuple(sorted(s)) for s in index.segment_stems)


def test_compute_match_with_an_index_returns_exactly_the_same_result():
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        assert compute_match(PROFILE, analysis, index) == compute_match(PROFILE, analysis)


def test_compute_match_with_precomputed_keywords_returns_exactly_the_same_result():
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        expected = compute_match(PROFILE, analysis)
        assert compute_match(PROFILE, analysis, index, job_keywords(analysis)) == expected
        assert compute_match(PROFILE, analysis, keywords=job_keywords(analysis)) == expected


def test_compute_match_on_an_empty_profile_is_unchanged_by_the_index():
    empty = {"skills": {}}
    for analysis in ANALYSES:
        assert compute_match(empty, analysis, index_resume(empty)) == compute_match(empty, analysis)


def test_compute_job_match_passes_the_index_and_keywords_through_unchanged():
    job = Job(source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
              description="x", requirements=[], skills=[], url="https://example.com/1")
    user = {"remote_preference": None, "preferred_cities": ["London"], "preferred_countries": [],
            "salary_min": None, "salary_currency": None}
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        expected = compute_job_match(PROFILE, user, job, analysis)
        assert compute_job_match(PROFILE, user, job, analysis, index) == expected
        assert compute_job_match(PROFILE, user, job, analysis, index, job_keywords(analysis)) == expected


def test_extend_index_equals_indexing_the_profile_with_the_skills_added():
    added = ["Kubernetes", "K8s", "Generative AI (LLMs)", "CI/CD; GitHub Actions"]
    extended_profile = copy.deepcopy(PROFILE)
    extended_profile["skills"]["_planner"] = list(added)

    extended = extend_index(index_resume(PROFILE), added)
    rebuilt = index_resume(extended_profile)

    assert extended.terms == rebuilt.terms
    assert extended.skill_tokens == rebuilt.skill_tokens
    assert extended.text_tokens == rebuilt.text_tokens
    assert extended.experience_tokens == rebuilt.experience_tokens
    assert _segment_multiset(extended) == _segment_multiset(rebuilt)
    for analysis in ANALYSES:
        assert compute_match(extended_profile, analysis, extended) == compute_match(extended_profile, analysis)


def test_extend_index_does_not_change_the_index_it_was_given():
    index = index_resume(PROFILE)
    terms_before = set(index.terms)
    segments_before = len(index.segment_stems)
    extend_index(index, ["Kubernetes"])
    assert set(index.terms) == terms_before
    assert len(index.segment_stems) == segments_before


def test_keyword_coverage_accepts_precomputed_segment_stems():
    segments = cv_segments(PROFILE)
    keywords = ["Airflow", "Kubernetes", "Natural Language Processing", "LLMs"]
    assert keyword_coverage(_segment_stems(segments), keywords) == keyword_coverage(segments, keywords)
    assert keyword_coverage([], keywords) == keyword_coverage("", keywords)
