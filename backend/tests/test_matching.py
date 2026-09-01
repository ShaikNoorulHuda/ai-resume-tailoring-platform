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
