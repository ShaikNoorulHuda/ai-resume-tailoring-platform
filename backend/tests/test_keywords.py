from app.core.keywords import job_keywords, keyword_coverage


def test_sentence_skills_become_keywords_without_noise():
    jd = {
        "required_skills": ["hands-on experience with LLM serving frameworks such as vLLM, SGLang, TensorRT-LLM or TGI, and the PyTorch ecosystem"],
        "technologies": ["Python", "CUDA"],
        "keywords": ["closely", "hiring", "data", "machine learning"],
    }
    kws = job_keywords(jd)
    for expected in ("Python", "CUDA", "vLLM", "SGLang", "TensorRT-LLM", "TGI", "machine learning"):
        assert expected in kws
    for noise in ("closely", "hiring", "data"):
        assert noise not in kws


def test_coverage_counts_abbreviations_and_plurals_but_not_partial_phrases():
    cv = "Built NLP models and LLM-based tools. Attention to detail."
    cov = keyword_coverage(cv, ["Natural Language Processing", "LLMs", "attention variants"])
    assert cov["matched"] == ["Natural Language Processing", "LLMs"]
    assert cov["missing"] == ["attention variants"]
    assert cov["score"] == 67


def test_curated_ats_keywords_come_first():
    jd = {"ats_keywords": ["model parallelism", "PyTorch"], "technologies": ["PyTorch", "Python"]}
    assert job_keywords(jd) == ["model parallelism", "PyTorch", "Python"]
