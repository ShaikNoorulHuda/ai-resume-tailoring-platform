import pytest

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
    assert split_project(omitted["Churn model"]["content"]) == ("Churn model", ["Built a churn model in Excel."])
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


def test_skill_omissions_say_why_a_job_skill_was_cut():
    asked = [f"Tech{i}" for i in range(MAX_SKILLS + 3)]
    profile = {**_master(), "skills": {"tools": [*asked, "Juggling"]}}
    _, selection = select(profile, {**JD, "technologies": asked})
    omitted = {o["title"]: o for o in selection["omitted"] if o["kind"] == "skill"}
    assert omitted["Juggling"]["detail"] == "not asked for by this job"
    assert omitted["Juggling"]["score"] == 0.0
    cut = [o for t, o in omitted.items() if t.startswith("Tech")]
    assert cut, "some job skills must be cut past the cap"
    assert all(o["score"] > 0 and o["detail"] == f"asked for by this job, but only {MAX_SKILLS} skills fit" for o in cut)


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
    # Same content; descriptions come back in the canonical "• "-marked form.
    assert [{**e, "description": split_bullets(e["description"])} for e in selected["experience"]] == [
        {**e, "description": split_bullets(e["description"])} for e in small["experience"]
    ]
    assert [split_project(p) for p in selected["projects"]] == [split_project(p) for p in small["projects"]]
    assert selected["certifications"] == small["certifications"]
    assert selected["achievements"] == small["achievements"]
    assert selection["omitted"] == []


from app.core.resume_text import split_project as _split_project
from app.core.selection import MIN_PROJECTS, fit_to_two_pages


def _fake_render(max_units: int):
    """Pretend renderer: pages grow with the number of bullets + projects +
    skills, so the loop's drop order can be asserted exactly."""
    def render(profile: dict) -> tuple[bytes, int]:
        units = sum(len(split_bullets(e.get("description"))) for e in profile["experience"])
        units += sum(1 + len(_split_project(p)[1]) for p in profile["projects"])
        units += sum(len(v) for v in profile["skills"].values())
        return b"%PDF", 1 if units <= max_units else 3
    return render


def _tailored() -> dict:
    return {
        "experience": [
            {"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nUsed Python.\nWrote docs.\nRan standups."},
            {"title": "Barista", "company": "Cafe", "description": "Served coffee.\nHandled cash."},
        ],
        "projects": [
            _project("NLP chatbot", "Built NLP chatbot in PyTorch.", "Added Python API.", "Wrote a blog post."),
            _project("Docker lab", "Containerised apps with Docker.", "Wrote notes."),
            _project("Recipe site", "Made a recipe website."),
        ],
        "skills": {"programming": ["Python", "Java"], "tools": ["Docker", "Excel"]},
        "key_skills": [],
    }


def test_fit_returns_untouched_profile_when_it_already_fits():
    result = fit_to_two_pages(_tailored(), JD, _fake_render(100))
    assert result.dropped == []
    assert result.fit_failed is False
    assert result.pages == 1
    assert result.profile == _tailored()


def test_fit_drops_extra_project_bullets_first():
    # 19 units initially (6 job bullets + 9 project units + 4 skills); allow 18 -> exactly one drop
    result = fit_to_two_pages(_tailored(), JD, _fake_render(18))
    assert [d["kind"] for d in result.dropped] == ["project_bullet"]
    assert result.dropped[0]["content"] == "Wrote a blog post."
    assert result.dropped[0]["reason"] == "fit"
    assert result.dropped[0]["parent"] == {"kind": "project", "title": "NLP chatbot"}


def test_fit_then_drops_lowest_scoring_project_but_keeps_minimum():
    # 18 after the bullet drop; Recipe site (score 0, 2 units) goes next -> 16
    result = fit_to_two_pages(_tailored(), JD, _fake_render(17))
    kinds = [d["kind"] for d in result.dropped]
    assert kinds == ["project_bullet", "project"]
    assert result.dropped[1]["title"] == "Recipe site"
    assert len(result.profile["projects"]) == MIN_PROJECTS


def test_fit_marks_failure_when_nothing_left_to_drop():
    result = fit_to_two_pages(_tailored(), JD, _fake_render(0))
    assert result.fit_failed is True
    assert result.pages == 3
    assert len(result.profile["projects"]) == MIN_PROJECTS
    # jobs are never removed and keep at least one bullet
    assert all(split_bullets(e["description"]) for e in result.profile["experience"])


def _render_with_lists(max_units: int):
    """Like _fake_render, plus one unit per certification and achievement."""

    def units(profile: dict) -> int:
        n = sum(len(split_bullets(e.get("description"))) for e in profile["experience"])
        n += sum(1 + len(_split_project(p)[1]) for p in profile["projects"])
        n += sum(len(v) for v in profile["skills"].values())
        return n + len(profile.get("certifications") or []) + len(profile.get("achievements") or [])

    def render(profile: dict) -> tuple[bytes, int]:
        return b"%PDF", 1 if units(profile) <= max_units else 3

    return render, units


def _tailored_with_lists() -> dict:
    profile = _tailored()
    profile["certifications"] = ["First Aid", "AWS Certified Developer", "Food Hygiene"]
    profile["achievements"] = ["Chess champion", "Won NLP hackathon", "Employee of the month"]
    return profile


def test_fit_drops_extra_certs_and_achievements_only_after_every_other_drop():
    render, units = _render_with_lists(0)
    floor = fit_to_two_pages(_tailored_with_lists(), JD, render)
    kinds = [d["kind"] for d in floor.dropped]
    first_list_drop = min(i for i, k in enumerate(kinds) if k in ("certification", "achievement"))
    assert all(k in ("certification", "achievement") for k in kinds[first_list_drop:])
    assert {"project_bullet", "project", "experience_bullet", "skill"} <= set(kinds[:first_list_drop])


def test_fit_keeps_the_best_matching_cert_and_achievement():
    render, _ = _render_with_lists(0)
    result = fit_to_two_pages(_tailored_with_lists(), JD, render)
    assert result.fit_failed is True  # nothing can reach 0 units
    assert result.profile["certifications"] == ["AWS Certified Developer"]
    assert result.profile["achievements"] == ["Won NLP hackathon"]
    dropped = {d["content"]: d for d in result.dropped if d["kind"] in ("certification", "achievement")}
    assert set(dropped) == {"First Aid", "Food Hygiene", "Chess champion", "Employee of the month"}
    assert all(d["reason"] == "fit" for d in dropped.values())


def test_fit_drops_only_as_many_list_items_as_needed():
    render, units = _render_with_lists(0)
    floor = fit_to_two_pages(_tailored_with_lists(), JD, render)
    lists_at_floor = len(floor.profile["certifications"]) + len(floor.profile["achievements"])
    # Units once every pre-existing drop is spent, with all 6 list items still there.
    before_lists = units(floor.profile) - lists_at_floor + 6
    render2, _ = _render_with_lists(before_lists - 2)
    result = fit_to_two_pages(_tailored_with_lists(), JD, render2)
    assert result.fit_failed is False
    assert len(result.profile["certifications"]) + len(result.profile["achievements"]) == 4


def test_fit_never_drops_the_only_cert_or_achievement():
    profile = _tailored()
    profile["certifications"] = ["First Aid"]
    profile["achievements"] = ["Chess champion"]
    render, _ = _render_with_lists(0)
    result = fit_to_two_pages(profile, JD, render)
    assert result.profile["certifications"] == ["First Aid"]
    assert result.profile["achievements"] == ["Chess champion"]


# --- batched page fit: same result as dropping one item per render, far fewer renders

import copy as _copy
import math as _math

from app.core.selection import _drop, _fit_candidates


def _big_tailored(jobs: int = 6, bullets: int = 6, projects: int = 4) -> dict:
    return {
        "experience": [
            {"title": f"Engineer {n}", "company": f"Co {n}", "description": "\n".join(
                f"• Built Python service {n}.{k} with Docker and wrote the runbook for the on-call team." for k in range(bullets)
            )}
            for n in range(jobs)
        ],
        "projects": [
            _project(f"Project {n}", *[f"• Shipped PyTorch feature {n}.{k}." for k in range(4)]) for n in range(projects)
        ],
        "skills": {"programming": ["Python", "Java", "Go"], "tools": ["Docker", "Excel", "Jira", "Figma"]},
        "key_skills": [],
    }


def _chars(profile: dict) -> int:
    total = sum(len(b) + 40 for e in profile["experience"] for b in split_bullets(e["description"]))
    total += sum(len(p) + 60 for p in profile["projects"])
    return total + sum(len(s) + 2 for v in profile["skills"].values() for s in v)


def _counting_measure(chars_per_page: int):
    calls = {"measure": 0, "render": 0}

    def measure(profile):
        calls["measure"] += 1
        filled = _chars(profile) / chars_per_page
        return max(1, _math.ceil(filled)), filled

    def render(profile):
        calls["render"] += 1
        filled = _chars(profile) / chars_per_page
        return b"%PDF", max(1, _math.ceil(filled))

    return calls, measure, render


def _one_at_a_time(profile: dict, fits) -> tuple[dict, list[tuple[str, str]]]:
    """Reference: drop the next item, check, repeat — no render budget."""
    weights = weighted_keywords(JD)
    current = _copy.deepcopy(profile)
    dropped = []
    while not fits(current):
        candidates = _fit_candidates(current, weights)
        if not candidates:
            break
        _, _, kind, i, j = min(candidates, key=lambda c: (c[0], c[1], -c[3], -c[4]))
        record = _drop(current, kind, i, j)
        dropped.append((record["kind"], record["content"]))
    return current, dropped


@pytest.mark.parametrize("fraction", [0.97, 0.9, 0.8, 0.7, 0.6, 0.5])
def test_batched_fit_matches_dropping_one_at_a_time(fraction):
    profile = _big_tailored()
    chars_per_page = int(_chars(profile) * fraction / 2)
    calls, measure, render = _counting_measure(chars_per_page)
    result = fit_to_two_pages(profile, JD, render, measure=measure)
    expected, expected_dropped = _one_at_a_time(profile, lambda p: _chars(p) <= 2 * chars_per_page)
    assert result.fit_failed is False
    assert result.pages <= 2
    assert result.profile == expected
    assert [(d["kind"], d["content"]) for d in result.dropped] == expected_dropped
    assert calls["measure"] + calls["render"] <= 14, calls


def test_batched_fit_is_not_capped_by_the_render_budget():
    from app.core.selection import MAX_FIT_RENDERS

    profile = _big_tailored(jobs=10, bullets=6, projects=6)
    chars_per_page = int(_chars(profile) * 0.5 / 2)
    calls, measure, render = _counting_measure(chars_per_page)
    result = fit_to_two_pages(profile, JD, render, measure=measure)
    _, expected_dropped = _one_at_a_time(profile, lambda p: _chars(p) <= 2 * chars_per_page)
    assert len(expected_dropped) > MAX_FIT_RENDERS
    assert result.fit_failed is False
    assert len(result.dropped) == len(expected_dropped)
    assert calls["measure"] + calls["render"] < MAX_FIT_RENDERS


def test_batched_fit_renders_the_final_pdf_once_with_the_full_ladder():
    profile = _big_tailored()
    chars_per_page = int(_chars(profile) * 0.7 / 2)
    calls, measure, _ = _counting_measure(chars_per_page)
    rendered = []

    def render(p):
        rendered.append(_copy.deepcopy(p))
        return b"%PDF-final", 2

    result = fit_to_two_pages(profile, JD, render, measure=measure)
    assert rendered == [result.profile]
    assert result.pdf == b"%PDF-final"


def test_batched_fit_heavy_overflow_fits_within_the_render_budget():
    from app.core.selection import MAX_FIT_RENDERS

    profile = _big_tailored(jobs=20, bullets=6, projects=10)
    chars_per_page = int(_chars(profile) * 0.5 / 2)
    calls, measure, render = _counting_measure(chars_per_page)
    result = fit_to_two_pages(profile, JD, render, measure=measure)
    expected, expected_dropped = _one_at_a_time(profile, lambda p: _chars(p) <= 2 * chars_per_page)
    assert len(expected_dropped) > 2 * MAX_FIT_RENDERS
    assert result.fit_failed is False
    assert result.profile == expected
    assert calls["measure"] + calls["render"] <= MAX_FIT_RENDERS


def test_batched_fit_with_non_monotonic_pages_returns_a_fitting_state_whose_predecessor_overflows():
    """If page count is not monotonic in the number of drops, the search
    still returns a state that fits and whose one-fewer-drop state was
    measured and overflows (a local minimum of the drop prefix)."""
    profile = _big_tailored()
    total = len(_one_at_a_time(profile, lambda p: False)[1])
    fitting = {total - 3, total - 2, total - 1, total, 5}  # a lone early "fits" at k=5
    measured: dict[int, int] = {}
    k_by_chars = {}

    def k_of(p):
        return k_by_chars[_chars(p)]

    # map each drop-prefix state to its k via its character count (strictly decreasing)
    state = _copy.deepcopy(profile)
    weights = weighted_keywords(JD)
    k_by_chars[_chars(state)] = 0
    for k in range(1, total + 1):
        _, _, kind, i, j = min(_fit_candidates(state, weights), key=lambda c: (c[0], c[1], -c[3], -c[4]))
        _drop(state, kind, i, j)
        k_by_chars[_chars(state)] = k

    def measure(p):
        k = k_of(p)
        measured[k] = 1 if k in fitting else 3
        return measured[k], float(measured[k])

    result = fit_to_two_pages(profile, JD, lambda p: (b"%PDF", 1 if k_of(p) in fitting else 3), measure=measure)
    k = len(result.dropped)
    assert result.fit_failed is False
    assert k in fitting
    assert measured.get(k - 1) == 3
