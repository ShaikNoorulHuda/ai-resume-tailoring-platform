from app.core.job_matching import JOB_MATCH_WEIGHTS, _score_location, _score_salary, compute_job_match
from app.models.job import Job


ANALYSIS = {
    "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
    "qualifications": [], "experience_requirements": [], "education_requirements": [],
    "technologies": [], "certifications": [], "keywords": [], "soft_skills": [],
}

RESUME_PROFILE = {
    "summary": None, "education": [], "experience": [],
    "skills": {"programming": ["python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "projects": [], "certifications": [], "achievements": [],
}


def _job(remote_type="on_site", location="London", salary_max=None, currency=None):
    return Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location=location,
        description="Build things.", requirements=[], skills=[], url="https://example.com/1",
        remote_type=remote_type, salary_max=salary_max, currency=currency,
    )


# --- location scoring ---

def test_location_scores_100_when_no_preference_set_at_all():
    job = _job()
    assert _score_location(job, {"remote_preference": None, "preferred_cities": [], "preferred_countries": []}) == 100.0


def test_location_scores_100_for_remote_job_when_user_accepts_remote():
    job = _job(remote_type="remote")
    profile = {"remote_preference": "remote", "preferred_cities": [], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


def test_location_scores_100_on_city_substring_match():
    job = _job(remote_type="on_site", location="Central London")
    profile = {"remote_preference": None, "preferred_cities": ["london"], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


def test_location_scores_100_on_country_substring_match():
    job = _job(remote_type="on_site", location="Manchester, UK")
    profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": ["uk"]}
    assert _score_location(job, profile) == 100.0


def test_location_scores_0_on_no_match():
    job = _job(remote_type="on_site", location="Manchester")
    profile = {"remote_preference": None, "preferred_cities": ["london"], "preferred_countries": ["france"]}
    assert _score_location(job, profile) == 0.0


def test_location_remote_job_with_non_remote_preference_falls_back_to_city_check():
    job = _job(remote_type="remote", location="London")
    profile = {"remote_preference": "onsite", "preferred_cities": ["london"], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


def test_location_remote_preference_is_case_insensitive():
    job = _job(remote_type="remote")
    profile = {"remote_preference": "  Remote  ", "preferred_cities": [], "preferred_countries": []}
    assert _score_location(job, profile) == 100.0


# --- salary scoring ---

def test_salary_scores_100_when_job_salary_max_unset():
    job = _job(salary_max=None)
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_when_user_salary_min_unset():
    job = _job(salary_max=60000)
    assert _score_salary(job, {"salary_min": None, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_on_currency_mismatch():
    job = _job(salary_max=40000, currency="USD")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_100_when_job_max_meets_or_exceeds_user_min():
    job = _job(salary_max=60000, currency="GBP")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 100.0


def test_salary_scores_50_within_15_percent_below_min():
    job = _job(salary_max=44000, currency="GBP")  # 44000 / 50000 = 0.88 -> within 15%
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 50.0


def test_salary_scores_0_beyond_15_percent_below_min():
    job = _job(salary_max=30000, currency="GBP")
    assert _score_salary(job, {"salary_min": 50000, "salary_currency": "GBP"}) == 0.0


# --- compute_job_match ---

def test_weights_sum_to_one():
    assert round(sum(JOB_MATCH_WEIGHTS.values()), 10) == 1.0


def test_compute_job_match_adds_location_and_salary_categories():
    job = _job(remote_type="remote", salary_max=60000, currency="GBP")
    user_profile = {
        "remote_preference": "remote", "preferred_cities": [], "preferred_countries": [],
        "salary_min": 50000, "salary_currency": "GBP",
    }
    result = compute_job_match(RESUME_PROFILE, user_profile, job, ANALYSIS)
    assert result["categories"]["location"] == 100
    assert result["categories"]["salary"] == 100
    assert set(result["categories"]) == set(JOB_MATCH_WEIGHTS)


def test_compute_job_match_requirements_pass_through_from_compute_match():
    from app.core.matching import compute_match

    job = _job()
    user_profile = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [], "salary_min": None, "salary_currency": None}
    base = compute_match(RESUME_PROFILE, ANALYSIS)
    result = compute_job_match(RESUME_PROFILE, user_profile, job, ANALYSIS)
    assert result["requirements"] == base["requirements"]


def test_compute_job_match_handles_empty_user_profile():
    job = _job()
    result = compute_job_match(RESUME_PROFILE, {}, job, ANALYSIS)
    assert result["categories"]["location"] == 100  # nothing to check -> 100
    assert result["categories"]["salary"] == 100
