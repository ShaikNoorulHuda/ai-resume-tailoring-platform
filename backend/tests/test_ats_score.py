from app.core.ats_score import compute_ats_score

FULL_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Experienced backend engineer with a track record of shipping reliable, scalable systems for high-growth teams.",
    "education": [{"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"}],
    "experience": [
        {
            "title": "Senior Engineer", "company": "Acme Corp", "start_date": "2020", "end_date": "Present",
            "description": "Led migration of 12 services to Kubernetes, reducing deploy time by 40 percent and cutting infrastructure costs.\nBuilt internal tooling adopted by 30 engineers across the organization, improving developer velocity.",
        }
    ],
    "projects": [],
    "skills": {"programming": ["Python"], "data": [], "cloud": ["AWS"], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [],
    "languages": [],
    "achievements": [],
}

EMPTY_PROFILE = {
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


def test_full_profile_scores_high_with_no_issues():
    result = compute_ats_score(FULL_PROFILE)
    assert result["score"] >= 90
    assert result["issues"] == []


def test_empty_profile_scores_low_with_multiple_issues():
    result = compute_ats_score(EMPTY_PROFILE)
    assert result["score"] < 30
    checks = {issue["check"] for issue in result["issues"]}
    assert "contact_info" in checks
    assert "core_sections" in checks
    assert "summary" in checks


def test_missing_contact_info_flagged():
    profile = {**FULL_PROFILE, "personal_information": {"name": "Jane", "email": None, "phone": None}}
    result = compute_ats_score(profile)
    assert any(i["check"] == "contact_info" for i in result["issues"])


def test_bullets_without_metrics_or_verbs_flagged():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Worked on stuff.\nHelped with things."}
    ]}
    result = compute_ats_score(profile)
    assert any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_bullet_with_digit_counts_as_quantified():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Reduced latency by 40 percent."}
    ]}
    result = compute_ats_score(profile)
    assert not any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_bullet_starting_with_action_verb_counts_as_quantified():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "Led the migration effort across three teams."}
    ]}
    result = compute_ats_score(profile)
    assert not any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_bullet_with_leading_marker_and_action_verb_counts_as_quantified():
    profile = {**FULL_PROFILE, "experience": [
        {"title": "Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
         "description": "• Led the migration effort across three teams."}
    ]}
    result = compute_ats_score(profile)
    assert not any(i["check"] == "quantified_bullets" for i in result["issues"])


def test_score_is_between_0_and_100():
    for profile in (FULL_PROFILE, EMPTY_PROFILE):
        result = compute_ats_score(profile)
        assert 0 <= result["score"] <= 100
