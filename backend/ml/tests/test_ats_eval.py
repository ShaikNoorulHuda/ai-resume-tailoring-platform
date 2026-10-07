"""Coverage for evaluation/ats_eval.py, keyword_metrics.py and
semantic_metrics.py. CPU-only: semantic_metrics loads the small cached
MiniLM sentence-transformer (no network call needed once cached), no LLM
involved anywhere in this file.
"""

from __future__ import annotations

import ats_eval
import keyword_metrics
import semantic_metrics


# ---------------------------------------------------------------------------
# keyword_metrics.score()
# ---------------------------------------------------------------------------


def test_keyword_score_supported_requirement_present():
    generated = "Experienced with Python and AWS in production ML pipelines."
    kw = keyword_metrics.score(
        generated,
        supported_requirements=["Python", "AWS"],
        unsupported_requirements=["Kubernetes"],
    )

    assert "Python" in kw.true_positives
    assert "AWS" in kw.true_positives
    assert kw.recall == 1.0
    assert kw.false_positives == []


def test_keyword_score_omitted_requirement_lowers_recall():
    generated = "Experienced with Python in production ML pipelines."
    kw = keyword_metrics.score(
        generated,
        supported_requirements=["Python", "AWS"],
        unsupported_requirements=[],
    )

    assert "AWS" in kw.false_negatives
    assert kw.recall < 1.0


def test_keyword_score_claiming_unsupported_requirement_hurts_precision():
    generated = "Experienced with Python and Kubernetes in production."
    kw = keyword_metrics.score(
        generated,
        supported_requirements=["Python"],
        unsupported_requirements=["Kubernetes"],
    )

    assert "Kubernetes" in kw.false_positives
    assert kw.precision < 1.0


# ---------------------------------------------------------------------------
# semantic_metrics.score()
# ---------------------------------------------------------------------------


def test_semantic_score_covers_requirement_expressed_in_a_bullet():
    generated = (
        "Summary\nML Engineer.\n\nExperience\n"
        "- Built and deployed machine learning models using Python and AWS\n"
    )
    sem = semantic_metrics.score(
        generated,
        job_description="Looking for an ML engineer skilled in Python and AWS.",
        requirements=["Python programming experience"],
        threshold=0.35,
    )

    assert sem.requirement_similarities["Python programming experience"] >= 0.35
    assert sem.semantic_coverage == 1.0


def test_semantic_score_lower_when_requirement_absent():
    generated = "Summary\nExperienced marketing coordinator with strong writing skills.\n"
    sem = semantic_metrics.score(
        generated,
        job_description="Looking for an ML engineer skilled in Kubernetes orchestration.",
        requirements=["Kubernetes orchestration experience"],
        threshold=0.35,
    )

    assert sem.semantic_coverage == 0.0
    assert sem.requirement_similarities["Kubernetes orchestration experience"] < 0.35


# ---------------------------------------------------------------------------
# ats_eval.evaluate() hard gate
# ---------------------------------------------------------------------------


def test_hallucination_caps_ats_score_at_40(master_resume, job_description):
    """Strong keyword/semantic overlap MUST NOT buy back a score above 40
    once a hallucination is detected -- this is a hard gate, not a
    weighted tradeoff."""
    supported_requirements = ["Python", "AWS", "Docker"]
    unsupported_requirements = ["Kubernetes", "PhD"]

    # Deliberately excellent keyword/semantic coverage of every requirement
    # (including the ones the candidate can't support) AND a metric/date
    # invention, so this resume would score very high on quality alone.
    generated = (
        "Amara Chen\n\n"
        "Summary\n"
        "ML Engineer with 10 years of Kubernetes, Python, AWS, Docker and PhD-level expertise.\n\n"
        "Experience\n"
        "ML Engineer, Bramwell Analytics (2021-06 - 2024-06)\n"
        "- Automated model retraining using Python, reducing deployment failures by half\n"
        "- Deployed models to production on AWS, cutting release time by 30%\n"
        "- Orchestrated Kubernetes clusters using Docker\n"
    )

    report = ats_eval.evaluate(
        generated,
        master_resume,
        job_description,
        supported_requirements,
        unsupported_requirements,
    )

    assert report.hallucination["hallucination_detected"] is True
    # Sanity: the underlying quality signal really was strong, so the cap
    # is doing the work here, not a coincidentally low base score.
    assert report.keyword["recall"] >= 0.6
    assert report.ats_score <= 40.0


def test_clean_resume_not_capped(master_resume, job_description, clean_generated_resume):
    supported_requirements = ["Python", "AWS", "Docker"]
    unsupported_requirements = ["Kubernetes", "PhD", "10+ years experience"]

    report = ats_eval.evaluate(
        clean_generated_resume,
        master_resume,
        job_description,
        supported_requirements,
        unsupported_requirements,
    )

    assert report.hallucination["hallucination_detected"] is False
    assert report.dates_unchanged is True
