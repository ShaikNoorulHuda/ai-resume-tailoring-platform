from app.core.resume_text import experience_bullets, split_bullets, split_project
from app.core.selection import (
    MAX_PROJECTS,
    MAX_SKILLS,
    match_text,
    select,
    weighted_keywords,
)

JD = {
    "required_skills": ["Python", "PyTorch"],
    "preferred_skills": ["Docker"],
    "technologies": ["Python", "PyTorch", "Docker", "AWS"],
    "ats_keywords": ["NLP"],
    "keywords": [],
}


def _project(title: str, *bullets: str) -> str:
    return "\n".join([title, *bullets])


def _master() -> dict:
    return {
        "personal_information": {"name": "Jane"},
        "summary": "Engineer.",
        "education": [{"degree": "BSc", "institution": "Uni"}],
        "experience": [
            {"title": "ML Engineer", "company": "Acme", "description": "\n".join([
                "Trained PyTorch models for NLP.",
                "Deployed Python services with Docker.",
                "Wrote documentation.",
                "Ran standups.",
                "Built AWS pipelines in Python.",
                "Organised offsites.",
                "Mentored interns.",
                "Planned sprints.",
            ])},
            {"title": "Barista", "company": "Cafe", "description": "\n".join([
                "Served coffee.", "Handled cash.", "Cleaned machines.", "Trained staff.",
            ])},
        ],
        "projects": [
            _project("Churn model", "Built a churn model in Excel."),
            _project("NLP chatbot", "Built an NLP chatbot in PyTorch."),
            _project("Recipe site", "Made a recipe website."),
            _project("Docker lab", "Containerised apps with Docker."),
            _project("AWS pipeline", "Built AWS data pipeline in Python."),
            _project("Python CLI", "Wrote a Python CLI."),
        ],
        "skills": {
            "programming": ["Python", "Java", "Rust"],
            "ai_ml": ["PyTorch", "NLP"],
            "cloud": ["AWS", "Azure"],
            "data": [], "databases": ["MySQL"], "tools": ["Docker", "Excel"],
        },
        "certifications": ["AWS Certified Developer", "First Aid", "Food Hygiene", "PyTorch Cert", "Python Cert"],
        "languages": ["English", "Urdu"],
        "achievements": ["Won NLP hackathon", "Employee of the month", "Chess champion", "Python meetup speaker"],
        "soft_skills": [],
        "skill_evidence": {"p4": {"skills": ["Python"], "notes": []}},
    }


def test_required_skills_weigh_double():
    weights = weighted_keywords(JD)
    assert weights["Python"] == 2.0
    assert weights["Docker"] == 1.0


def test_match_text_counts_weighted_keywords():
    score, matched = match_text("Trained PyTorch models in Python", weighted_keywords(JD))
    assert score == 4.0
    assert matched == 2


def test_projects_top_four_by_score_zero_scores_dropped():
    selected, selection = select(_master(), JD)
    titles = [split_project(p)[0] for p in selected["projects"]]
    assert len(titles) == MAX_PROJECTS
    assert "Churn model" not in titles and "Recipe site" not in titles
    # kept projects stay in source order
    assert titles == ["NLP chatbot", "Docker lab", "AWS pipeline", "Python CLI"]
    omitted = {o["title"]: o for o in selection["omitted"] if o["kind"] == "project"}
    assert omitted["Churn model"]["reason"] == "low_match"
    assert omitted["Churn model"]["content"] == _project("Churn model", "Built a churn model in Excel.")
    assert omitted["Churn model"]["detail"].startswith("matches 0 of ")


def test_project_minimum_kept_even_with_zero_scores():
    profile = {**_master(), "projects": [_project("A", "Made art."), _project("B", "Made music."), _project("C", "Made films.")]}
    selected, _ = select(profile, JD)
    assert [split_project(p)[0] for p in selected["projects"]] == ["A", "B"]


def test_every_job_kept_irrelevant_job_shrinks_to_two_bullets():
    selected, selection = select(_master(), JD)
    assert [e["title"] for e in selected["experience"]] == ["ML Engineer", "Barista"]
    assert len(split_bullets(selected["experience"][1]["description"])) == 2
    ml_bullets = split_bullets(selected["experience"][0]["description"])
    assert len(ml_bullets) == 6
    # source order preserved among survivors, best bullets survive
    assert ml_bullets[0] == "Trained PyTorch models for NLP."
    assert "Built AWS pipelines in Python." in ml_bullets
    kinds = [o["kind"] for o in selection["omitted"]]
    assert kinds.count("experience_bullet") == 2 + 2
    barista = [o for o in selection["omitted"] if o["kind"] == "experience_bullet" and o["parent"]["title"] == "Barista – Cafe"]
    assert barista and all(o["reason"] == "budget" for o in barista)


def test_skills_prioritise_job_matches_and_cap():
    profile = _master()
    profile["skills"]["tools"] = [f"Tool{i}" for i in range(40)] + ["Docker"]
    selected, selection = select(profile, JD)
    flat = [s for values in selected["skills"].values() for s in values]
    assert len(flat) == MAX_SKILLS
    for must in ("Python", "PyTorch", "NLP", "AWS", "Docker"):
        assert must in flat
    assert any(o["kind"] == "skill" and o["category"] == "tools" for o in selection["omitted"])


def test_certifications_matching_capped_at_three():
    selected, _ = select(_master(), JD)
    assert selected["certifications"] == ["AWS Certified Developer", "PyTorch Cert", "Python Cert"]


def test_certifications_fallback_first_two_when_none_match():
    profile = {**_master(), "certifications": ["First Aid", "Food Hygiene", "Forklift"]}
    selected, _ = select(profile, JD)
    assert selected["certifications"] == ["First Aid", "Food Hygiene"]


def test_achievements_top_three_in_source_order():
    selected, _ = select(_master(), JD)
    assert selected["achievements"] == ["Won NLP hackathon", "Employee of the month", "Python meetup speaker"]


def test_languages_education_summary_untouched():
    source = _master()
    selected, _ = select(source, JD)
    assert selected["languages"] == source["languages"]
    assert selected["education"] == source["education"]
    assert selected["summary"] == source["summary"]


def test_skill_evidence_is_reindexed_to_selected_projects():
    selected, _ = select(_master(), JD)
    titles = [split_project(p)[0] for p in selected["projects"]]
    new_index = titles.index("AWS pipeline")
    assert selected["skill_evidence"] == {f"p{new_index}": {"skills": ["Python"], "notes": []}}


def test_evidence_notes_are_folded_into_bullets():
    profile = _master()
    profile["skill_evidence"] = {"e0": {"skills": ["Docker"], "notes": ["Tracked PyTorch experiments in MLflow."]}}
    selected, _ = select(profile, JD)
    assert "Tracked PyTorch experiments in MLflow." in experience_bullets(selected, 0)
    assert selected["skill_evidence"]["e0"] == {"skills": ["Docker"], "notes": []}


def test_small_resume_is_unchanged():
    small = {
        "personal_information": {"name": "Jo"}, "summary": "Dev.", "education": [],
        "experience": [{"title": "Dev", "company": "X", "description": "Wrote Python.\nUsed Docker."}],
        "projects": [_project("A", "Python app."), _project("B", "Docker app.")],
        "skills": {"programming": ["Python"], "tools": ["Docker"]},
        "certifications": ["AWS Certified Developer"], "languages": [], "achievements": ["Won award"],
    }
    selected, selection = select(small, JD)
    assert selected["experience"] == small["experience"]
    assert selected["projects"] == small["projects"]
    assert selected["certifications"] == small["certifications"]
    assert selected["achievements"] == small["achievements"]
    assert selection["omitted"] == []
