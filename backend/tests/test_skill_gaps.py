import copy
from datetime import datetime, timedelta, timezone

from app.core.application_priority import priority_for_score
from app.core.skill_gaps import (
    APPLY_FIRST_MIN,
    BAND_ORDER,
    MAX_JOBS,
    STRONG_MATCH_MIN,
    baseline,
    candidate_skills,
    cap_jobs,
    current_bands,
    learning_path,
    match_item,
    plan,
    rank,
    simulate,
    skill_key,
    with_skills,
)

PROFILE = {
    "summary": "Data engineer who builds batch pipelines.",
    "experience": [{"title": "Data Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
                    "description": "Built ETL pipelines in Python and Airflow for reporting."}],
    "education": [], "projects": [],
    "skills": {"programming": ["Python"], "data": ["Airflow"], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "achievements": [], "soft_skills": [], "languages": [], "skill_evidence": {},
}
USER = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [],
        "salary_min": None, "salary_currency": None}


def _analysis(required=(), preferred=(), tech=(), keywords=()):
    return {"required_skills": list(required), "preferred_skills": list(preferred), "technologies": list(tech),
            "responsibilities": [], "qualifications": [], "experience_requirements": [],
            "education_requirements": [], "certifications": [], "keywords": list(keywords), "soft_skills": []}


def _job(job_id, **analysis):
    return {"id": job_id, "kind": "job", "title": f"Job {job_id}", "company": "Co", "url": f"/jobs/{job_id}",
            "analysis": _analysis(**analysis),
            "job_fields": {"location": "London", "remote_type": None, "salary_max": None, "currency": None}}


def _jd(jd_id, **analysis):
    return {"id": jd_id, "kind": "jd", "title": f"JD {jd_id}", "company": None,
            "url": f"/job-descriptions/{jd_id}", "analysis": _analysis(**analysis), "job_fields": None}


JOBS = [
    _job("k1", required=["Python", "Kubernetes"]),                      # 84 Strong Match
    _job("k2", required=["Python", "Airflow", "Kubernetes"], tech=["Docker"]),  # 76 Strong Match
    _job("k3", required=["Python", "Kubernetes", "Terraform"]),         # 78 Strong Match
    _job("t1", required=["PyTorch"], tech=["pytorch"]),                 # 55 Consider
    _job("x1", required=["Excel"]),                                     # 67 Consider
    _jd("d1", required=["Python", "K8s"]),                              # 80 Strong Match (compute_match)
    _job("own", required=["Python", "Airflow"]),                        # 100 Apply First
    _job("s1", required=["Experience deploying services on Kubernetes in production"]),  # Strong Match
]


def _candidates(jobs=JOBS, profile=PROFILE):
    return candidate_skills(baseline(profile, USER, jobs), profile)


def _by_skill(ranked):
    return {r["skill"]: r for r in ranked}


def test_thresholds_match_the_app_bands():
    assert priority_for_score(STRONG_MATCH_MIN) == "Strong Match"
    assert priority_for_score(STRONG_MATCH_MIN - 1) == "Consider"
    assert priority_for_score(APPLY_FIRST_MIN) == "Apply First"
    assert BAND_ORDER == ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]


def test_baseline_scores_jobs_with_job_match_and_unlinked_jds_with_plain_match():
    from app.core.keywords import job_keywords
    from app.core.matching import compute_match

    matches = baseline(PROFILE, USER, JOBS)
    by_id = {m["job"]["id"]: m for m in matches}
    assert [m["job"]["id"] for m in matches] == [j["id"] for j in JOBS]
    assert by_id["t1"]["score"] == 55 and by_id["t1"]["band"] == "Consider"
    assert by_id["own"]["score"] == 100 and by_id["own"]["band"] == "Apply First"
    assert by_id["d1"]["score"] == compute_match(PROFILE, JOBS[5]["analysis"])["overall_score"]
    assert by_id["k1"]["job_keywords"] == job_keywords(JOBS[0]["analysis"])


def test_candidates_merge_synonyms_and_case_and_rank_by_jobs_asking():
    cands = _candidates()
    assert [c["skill"] for c in cands] == ["Kubernetes", "Docker", "Excel", "PyTorch", "Terraform"]
    kube = cands[0]
    assert kube["key"] == "kubernetes"
    assert kube["variants"] == ["Kubernetes", "K8s"]
    assert kube["jobs_asking"] == 4
    assert kube["job_ids"] == ["k1", "k2", "k3", "d1"]
    torch = next(c for c in cands if c["key"] == "pytorch")
    assert torch["variants"] == ["PyTorch", "pytorch"]
    assert torch["jobs_asking"] == 1


def test_candidates_never_include_skills_the_matcher_already_sees():
    keys = {c["key"] for c in _candidates()}
    assert "python" not in keys and "airflow" not in keys

    profile = copy.deepcopy(PROFILE)
    profile["skills"]["tools"] = ["k8s"]
    assert "kubernetes" not in {c["key"] for c in _candidates(profile=profile)}


def test_a_skill_the_user_confirmed_is_never_a_candidate():
    # "I already have this" / "I have this" store the skill in
    # skill_evidence[entry].skills, not in the Skills list. The matcher
    # still scores the requirement as missing; the planner must not tell the
    # user to learn a skill they confirmed.
    profile = copy.deepcopy(PROFILE)
    profile["skill_evidence"] = {"e0": {"skills": ["Kubernetes"], "notes": ["Ran our Airflow workers on it."]}}
    matches = baseline(profile, USER, JOBS)
    keys = {c["key"] for c in candidate_skills(matches, profile)}
    assert "kubernetes" not in keys
    assert {"docker", "excel", "pytorch", "terraform"} <= keys

    # An abbreviation the user confirmed folds the same way.
    profile["skill_evidence"] = {"e0": {"skills": ["k8s"], "notes": []}}
    assert "kubernetes" not in {c["key"] for c in _candidates(profile=profile)}


def test_confirmed_skills_do_not_change_any_score():
    from app.core.keywords import job_keywords

    profile = copy.deepcopy(PROFILE)
    profile["skill_evidence"] = {"e0": {"skills": ["Kubernetes"], "notes": []}}
    matches = baseline(profile, USER, JOBS)
    for match, job in zip(matches, JOBS):
        assert match["score"] == match_item(profile, USER, job, None, job_keywords(job["analysis"]))["overall_score"]
    assert plan(profile, USER, JOBS)["current_bands"] == current_bands(matches)


def test_candidates_skip_sentence_length_requirements():
    assert all(len(c["skill"].split()) <= 4 for c in _candidates())
    assert not any("deploying" in c["skill"] for c in _candidates())


def test_candidates_respect_the_limit():
    matches = baseline(PROFILE, USER, JOBS)
    assert len(candidate_skills(matches, PROFILE, limit=2)) == 2


def test_ad_wording_is_the_job_ads_own_phrase():
    jobs = [_job("a1", required=["Hands-on experience with Kubernetes, Helm and Terraform in production"])]
    kube = next(c for c in _candidates(jobs) if c["key"] == "kubernetes")
    assert kube["ad_wording"] == ["Hands-on experience with Kubernetes, Helm and Terraform in production"]


def test_skill_key_folds_case_abbreviations_and_plural_abbreviations():
    assert skill_key("PyTorch") == skill_key("pytorch") == "pytorch"
    assert skill_key("K8s") == "kubernetes"
    assert skill_key("LLMs") == skill_key("LLM") == "large language model"


def test_simulated_scores_equal_a_full_rescore_of_every_job():
    matches = baseline(PROFILE, USER, JOBS)
    for cand in candidate_skills(matches, PROFILE):
        full_profile = with_skills(PROFILE, cand["variants"])
        for match, sim in zip(matches, simulate(PROFILE, USER, matches, [cand])):
            assert sim["after"] == match_item(full_profile, USER, match["job"])["overall_score"], (cand["skill"], sim)


def test_unrelated_jobs_are_not_rescored_and_do_not_change():
    matches = baseline(PROFILE, USER, JOBS)
    kube = next(c for c in candidate_skills(matches, PROFILE) if c["key"] == "kubernetes")
    sims = {s["id"]: s for s in simulate(PROFILE, USER, matches, [kube])}
    for job_id in ("t1", "x1", "own"):
        assert sims[job_id]["rescored"] is False
        assert sims[job_id]["after"] == sims[job_id]["before"]
    assert sims["k1"]["rescored"] is True and sims["k1"]["after"] > sims["k1"]["before"]


def test_rank_reports_band_moves_and_counts():
    matches = baseline(PROFILE, USER, JOBS)
    ranked = rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    torch = _by_skill(ranked)["PyTorch"]
    assert torch["jobs_asking"] == 1
    assert torch["jobs_to_strong"] == 1
    assert torch["jobs_to_apply_first"] == 1
    assert torch["avg_gain"] == 45.0
    assert torch["band_moves"] == [{
        "job_id": "t1", "title": "Job t1", "company": "Co", "url": "/jobs/t1",
        "from": "Consider", "to": "Apply First", "before": 55, "after": 100,
    }]

    kube = _by_skill(ranked)["Kubernetes"]
    assert kube["jobs_to_strong"] == 0
    assert kube["jobs_to_apply_first"] == 4
    assert kube["avg_gain"] == 14.5  # (16 + 11 + 11 + 20) / 4
    assert [m["job_id"] for m in kube["band_moves"]] == ["d1", "k1", "k3", "k2"]
    assert kube["ad_wording"] == ["Kubernetes", "K8s"]
    for move in kube["band_moves"]:
        assert move["from"] == priority_for_score(move["before"])
        assert move["to"] == priority_for_score(move["after"])


def test_rank_sorts_by_jobs_to_strong_then_avg_gain_then_name():
    matches = baseline(PROFILE, USER, JOBS)
    ranked = rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert [r["skill"] for r in ranked] == ["PyTorch", "Excel", "Kubernetes", "Docker", "Terraform"]


def test_simulate_and_rank_never_mutate_the_profile():
    before = copy.deepcopy(PROFILE)
    matches = baseline(PROFILE, USER, JOBS)
    rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert PROFILE == before
    assert "_planner" not in PROFILE["skills"]


def test_with_skills_copies():
    out = with_skills(PROFILE, ["Kubernetes"])
    assert out["skills"]["_planner"] == ["Kubernetes"]
    assert "_planner" not in PROFILE["skills"]


def test_cap_keeps_the_200_most_recently_updated():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    items = [{**_job(f"j{i}"), "updated_at": start + timedelta(minutes=i)} for i in range(MAX_JOBS + 5)]
    kept, capped = cap_jobs(items)
    assert capped is True
    assert len(kept) == MAX_JOBS == 200
    assert kept[0]["id"] == f"j{MAX_JOBS + 4}"
    assert {"j0", "j1", "j2", "j3", "j4"}.isdisjoint({k["id"] for k in kept})

    kept, capped = cap_jobs(items[:3])
    assert capped is False and [k["id"] for k in kept] == ["j2", "j1", "j0"]


def test_learning_path_is_greedy_with_cumulative_counts():
    matches = baseline(PROFILE, USER, JOBS)
    path = learning_path(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert path == [
        {"skill": "PyTorch", "new_strong": 1, "cumulative_strong": 7},
        {"skill": "Excel", "new_strong": 1, "cumulative_strong": 8},
        {"skill": "Kubernetes", "new_strong": 0, "cumulative_strong": 8},
    ]


def test_learning_path_respects_steps():
    matches = baseline(PROFILE, USER, JOBS)
    assert len(learning_path(PROFILE, USER, matches, candidate_skills(matches, PROFILE), steps=1)) == 1


def test_learning_path_stops_when_no_skill_moves_a_band():
    # Apply First already (88); adding Scala raises it to 100 but moves no band.
    jobs = [_job("p1", required=["Python"], preferred=["Scala"])]
    matches = baseline(PROFILE, USER, jobs)
    assert matches[0]["band"] == "Apply First"
    cands = candidate_skills(matches, PROFILE)
    assert [c["skill"] for c in cands] == ["Scala"]
    assert rank(PROFILE, USER, matches, cands)[0]["avg_gain"] > 0
    assert learning_path(PROFILE, USER, matches, cands) == []


def test_learning_path_with_a_precomputed_ranking_is_identical():
    matches = baseline(PROFILE, USER, JOBS)
    cands = candidate_skills(matches, PROFILE)
    ranked = rank(PROFILE, USER, matches, cands)
    assert learning_path(PROFILE, USER, matches, cands, ranked=ranked) == learning_path(PROFILE, USER, matches, cands)


def test_learning_path_cumulative_count_equals_a_full_rescore_with_every_chosen_skill():
    matches = baseline(PROFILE, USER, JOBS)
    cands = candidate_skills(matches, PROFILE)
    path = learning_path(PROFILE, USER, matches, cands)
    chosen = [next(c for c in cands if c["skill"] == stop["skill"]) for stop in path]
    learned = with_skills(PROFILE, [v for c in chosen for v in c["variants"]])
    rescored = [match_item(learned, USER, job)["overall_score"] for job in JOBS]
    assert path[-1]["cumulative_strong"] == sum(1 for s in rescored if s >= STRONG_MATCH_MIN)


def test_plan_returns_bands_skills_and_path():
    result = plan(PROFILE, USER, JOBS)
    assert result["current_bands"] == {"Apply First": 1, "Strong Match": 5, "Consider": 2, "Stretch": 0, "Low Match": 0}
    assert list(result["current_bands"]) == BAND_ORDER
    assert result["skills"][0]["skill"] == "PyTorch"
    assert [stop["skill"] for stop in result["path"]] == ["PyTorch", "Excel", "Kubernetes"]


def test_plan_with_no_jobs_is_empty():
    assert plan(PROFILE, USER, []) == {
        "current_bands": {band: 0 for band in BAND_ORDER}, "skills": [], "path": [],
    }
    assert current_bands([]) == {band: 0 for band in BAND_ORDER}


def test_plan_never_mutates_the_profile():
    before = copy.deepcopy(PROFILE)
    plan(PROFILE, USER, JOBS)
    assert PROFILE == before
    assert "_planner" not in PROFILE["skills"]
