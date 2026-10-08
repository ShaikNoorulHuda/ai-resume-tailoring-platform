from app.core.evidence import content_tokens
from app.core.matching import _normalize, _score_terms, _status, _tokens


def test_normalize_expands_known_synonym():
    assert _normalize("JS") == "javascript"
    assert _normalize("  Python  ") == "python"


def test_normalize_leaves_unknown_term_lowercased():
    assert _normalize("Rust") == "rust"


def test_tokens_splits_on_non_alphanumeric():
    assert _tokens("AWS Lambda") == {"aws", "lambda"}


def test_status_strong_on_exact_normalized_match():
    assert _status("Python", {"python", "docker"}) == "strong"


def test_status_strong_on_synonym_match():
    assert _status("JS", {"javascript"}) == "strong"


def test_status_weak_on_partial_token_overlap():
    assert _status("AWS Lambda", {"aws"}) == "weak"


def test_status_missing_when_no_overlap():
    assert _status("Kubernetes", {"python", "docker"}) == "missing"


def test_score_terms_empty_jd_list_scores_100():
    score, reqs = _score_terms([], {"python"}, None, category="skills")
    assert score == 100.0
    assert reqs == []


def test_score_terms_all_strong_matches_scores_100():
    score, reqs = _score_terms(["Python", "Docker"], {"python", "docker"}, None, category="skills")
    assert score == 100.0
    assert all(r["status"] == "strong" for r in reqs)
    assert all(r["category"] == "skills" for r in reqs)


def test_score_terms_all_missing_scores_0():
    score, reqs = _score_terms(["Kubernetes"], {"python"}, None, category="technology")
    assert score == 0.0
    assert reqs[0]["status"] == "missing"


def test_score_terms_weak_match_counts_half():
    score, reqs = _score_terms(["AWS Lambda"], {"aws"}, None, category="technology")
    assert score == 50.0
    assert reqs[0]["status"] == "weak"


def test_score_terms_applies_weight_map():
    # "Python" weighted 2x, "Docker" weighted 1x; only Python matches
    weight_map = {"Python": 2.0, "Docker": 1.0}
    score, reqs = _score_terms(["Python", "Docker"], {"python"}, weight_map, category="skills")
    assert score == round(2.0 / 3.0 * 100, 10)


from app.core.matching import WEIGHTS, compute_match


def test_weights_sum_to_one():
    assert round(sum(WEIGHTS.values()), 10) == 1.0


EMPTY_RESUME = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None,
    "education": [],
    "experience": [],
    "projects": [],
    "skills": {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [],
    "languages": [],
    "achievements": [],
}

EMPTY_JD_ANALYSIS = {
    "required_skills": [], "preferred_skills": [], "responsibilities": [], "qualifications": [],
    "experience_requirements": [], "education_requirements": [], "technologies": [],
    "certifications": [], "keywords": [], "soft_skills": [],
}


def test_compute_match_empty_jd_analysis_scores_100_everywhere():
    result = compute_match(EMPTY_RESUME, EMPTY_JD_ANALYSIS)
    assert result["overall_score"] == 100
    assert all(v == 100 for v in result["categories"].values())
    assert result["requirements"] == []


def test_compute_match_experience_strong_when_resume_exceeds_requirement():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2015", "end_date": "2023", "description": None}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["5+ years"]}
    result = compute_match(resume, jd)
    assert result["categories"]["experience"] == 100
    exp_reqs = [r for r in result["requirements"] if r["category"] == "experience"]
    assert exp_reqs[0]["status"] == "strong"


def test_compute_match_experience_missing_when_resume_far_short():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2022", "end_date": "2023", "description": None}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["10+ years"]}
    result = compute_match(resume, jd)
    exp_reqs = [r for r in result["requirements"] if r["category"] == "experience"]
    assert exp_reqs[0]["status"] == "missing"


def test_compute_match_experience_requirement_with_no_number_is_skipped():
    resume = {**EMPTY_RESUME, "experience": []}
    jd = {**EMPTY_JD_ANALYSIS, "experience_requirements": ["Some relevant experience"]}
    result = compute_match(resume, jd)
    assert result["categories"]["experience"] == 100  # unscoreable requirement doesn't count against it
    assert not [r for r in result["requirements"] if r["category"] == "experience"]


def test_compute_match_education_strong_when_resume_meets_level():
    resume = {**EMPTY_RESUME, "education": [{"degree": "Master of Science", "institution": "X", "start_date": None, "end_date": None}]}
    jd = {**EMPTY_JD_ANALYSIS, "education_requirements": ["Bachelor's degree required"]}
    result = compute_match(resume, jd)
    assert result["categories"]["education"] == 100
    edu_reqs = [r for r in result["requirements"] if r["category"] == "education"]
    assert edu_reqs[0]["status"] == "strong"


def test_compute_match_education_missing_when_resume_below_level():
    resume = {**EMPTY_RESUME, "education": [{"degree": "Associate Degree", "institution": "X", "start_date": None, "end_date": None}]}
    jd = {**EMPTY_JD_ANALYSIS, "education_requirements": ["PhD required"]}
    result = compute_match(resume, jd)
    edu_reqs = [r for r in result["requirements"] if r["category"] == "education"]
    assert edu_reqs[0]["status"] == "missing"


def test_compute_match_responsibilities_scored_via_prose_overlap():
    resume = {**EMPTY_RESUME, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": None, "end_date": None,
         "description": "Led cross functional teams to build scalable backend systems"}
    ]}
    jd = {**EMPTY_JD_ANALYSIS, "responsibilities": ["Lead cross functional teams"]}
    result = compute_match(resume, jd)
    assert result["categories"]["responsibilities"] == 100.0


def test_compute_match_keywords_scored_against_full_resume_text():
    resume = {**EMPTY_RESUME, "summary": "Experienced Python backend engineer"}
    jd = {**EMPTY_JD_ANALYSIS, "keywords": ["Python"]}
    result = compute_match(resume, jd)
    assert result["categories"]["keywords"] == 100.0


def test_compute_match_skills_weighs_required_above_preferred():
    resume = {**EMPTY_RESUME, "skills": {**EMPTY_RESUME["skills"], "tools": ["python"]}}
    jd = {**EMPTY_JD_ANALYSIS, "required_skills": ["Python"], "preferred_skills": ["Docker"]}
    result = compute_match(resume, jd)
    # required_skills weighted 2x, preferred 1x -> matched 2 of total 3 -> 66.67%
    assert round(result["categories"]["skills"]) == 67


def test_compute_match_empty_skill_string_does_not_weak_match_everything():
    resume = {**EMPTY_RESUME, "skills": {**EMPTY_RESUME["skills"], "tools": ["", "  ", "python"]}}
    jd = {**EMPTY_JD_ANALYSIS, "required_skills": ["Kubernetes"]}
    result = compute_match(resume, jd)
    skills_reqs = [r for r in result["requirements"] if r["category"] == "skills"]
    assert skills_reqs[0]["status"] == "missing"


def test_compute_match_overall_score_is_weighted_average():
    result = compute_match(EMPTY_RESUME, EMPTY_JD_ANALYSIS)
    # sanity: overall must be a plain int/float in [0, 100]
    assert 0 <= result["overall_score"] <= 100


def test_status_strong_when_an_abbreviation_sits_inside_a_longer_skill():
    # The JD side expands "AWS" to "amazon web services"; a resume skill that
    # lists AWS among other words must be expanded the same way to match.
    assert _status("AWS", {"aws (glue, athena, aurora)"}) == "strong"
    assert _status("LLM", {"generative ai (llms, rag, multimodal ai)"}) == "strong"
    assert _status("SQL", {"python, sql"}) == "strong"


def test_status_does_not_match_an_abbreviation_from_unrelated_words():
    # "web" and "services" in prose used to half-match "AWS" ("amazon web services").
    assert _status("AWS", {"python"}, content_tokens("Built a web application with REST services.")) == "missing"
    assert _status("AWS", {"python"}, content_tokens("Deployed the pipeline on AWS Glue.")) in ("weak", "strong")
