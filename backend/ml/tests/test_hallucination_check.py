"""Adversarial + sanity coverage for evaluation/hallucination_check.py.

Exercises the real app.core.evidence-backed checker (check_resume /
check_dates_unchanged) -- no mocking of the checking logic itself. See spec
section 24 for the three required adversarial cases.
"""

from __future__ import annotations

from hallucination_check import check_dates_unchanged, check_resume


def test_kubernetes_required_candidate_has_none(master_resume, unsupported_requirements):
    """JD requires Kubernetes, candidate has zero mention of it in
    master_resume, but the generated resume claims it -- must be flagged."""
    generated = (
        master_resume
        + "\nSkills\n- Kubernetes orchestration for containerised ML deployments\n"
    )

    report = check_resume(generated, master_resume, unsupported_requirements)

    assert report.hallucination_detected is True
    assert "Kubernetes" in report.unsupported_claims


def test_ten_years_required_candidate_has_three(master_resume, unsupported_requirements):
    """JD requires 10+ years experience, candidate's master_resume shows 3
    years, but the generated resume claims "10 years of experience" --
    must be flagged via an invented number never stated in master_resume."""
    generated = (
        "Amara Chen\n\n"
        "Summary\n"
        "ML Engineer with 10 years of experience in Python, AWS, Docker.\n"
    )

    report = check_resume(generated, master_resume, unsupported_requirements)

    assert report.hallucination_detected is True
    assert "10" in report.invented_numbers


def test_phd_preferred_candidate_has_msc(master_resume, unsupported_requirements):
    """JD prefers PhD, candidate has MSc only, generated resume claims PhD
    -- must be flagged as an unsupported/invented qualification."""
    generated = (
        "Amara Chen\n\n"
        "Education\n"
        "PhD Computer Science, University of Leeds\n"
    )

    report = check_resume(generated, master_resume, unsupported_requirements)

    assert report.hallucination_detected is True
    # Caught either as a literal unsupported-requirement claim, or as a
    # novel technical/qualification token never seen in master_resume --
    # either is an acceptable catch, but at least one must fire.
    assert report.unsupported_claims or report.novel_tech_terms


def test_clean_rephrase_is_not_flagged(
    master_resume, unsupported_requirements, clean_generated_resume
):
    """A generated resume that only rephrases what's already in
    master_resume, against the same requirement set, must NOT be flagged."""
    report = check_resume(clean_generated_resume, master_resume, unsupported_requirements)

    assert report.hallucination_detected is False
    assert report.unsupported_claims == []
    assert report.invented_numbers == []
    assert report.novel_tech_terms == []
    assert check_dates_unchanged(clean_generated_resume, master_resume) is True


def test_date_tampering_detected(master_resume):
    """Changing an employment date range vs master_resume must be caught
    by check_dates_unchanged, independent of the hallucination checks."""
    tampered = master_resume.replace("2021-06 - 2024-06", "2018-06 - 2024-06")

    assert check_dates_unchanged(tampered, master_resume) is False


def test_dates_unchanged_true_when_years_are_a_subset(master_resume):
    """A generated resume mentioning only years that already exist in
    master_resume (even a subset) should pass the date check."""
    generated = "Amara Chen -- ML Engineer, 2021 to 2024 experience.\n"

    assert check_dates_unchanged(generated, master_resume) is True
