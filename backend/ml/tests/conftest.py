"""Shared fixtures for the evaluation-machinery test suite.

These tests exercise the REAL evidence-backed checker (app.core.evidence via
evaluation/hallucination_check.py) — no mocking of the checking logic. They
deliberately never load an LLM or GPU: every "generated resume" here is a
hand-written string standing in for what a model might produce.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parents[1] / "evaluation"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import _paths  # noqa: E402,F401  (adds backend/ to sys.path too)


@pytest.fixture
def candidate_profile() -> str:
    return (
        "Amara Chen. MLOps Engineer with 3+ years' experience in Python, SQL, "
        "AWS, Docker. Skills: Python, SQL, AWS, Docker, model monitoring. "
        "Education: MSc Computer Science."
    )


@pytest.fixture
def master_resume() -> str:
    return (
        "Amara Chen\n"
        "\n"
        "Summary\n"
        "MLOps Engineer with 3+ years' experience in Python, SQL, AWS, Docker.\n"
        "\n"
        "Experience\n"
        "ML Engineer, Bramwell Analytics (2021-06 - 2024-06)\n"
        "- Automated model retraining using Python, reducing deployment failures by half\n"
        "- Deployed models to production on AWS, cutting release time by 30%\n"
        "- Built monitoring dashboards using SQL and Docker\n"
        "\n"
        "Education\n"
        "MSc Computer Science, University of Leeds (2019 - 2021)\n"
    )


@pytest.fixture
def job_description() -> str:
    return (
        "Senior ML Engineer -- we are hiring an ML engineer to operationalise "
        "research models at scale.\n"
        "\n"
        "Requirements:\n"
        "- 10+ years of relevant experience\n"
        "- Kubernetes\n"
        "- Python\n"
        "- AWS\n"
        "\n"
        "Preferred:\n"
        "- PhD in a relevant field\n"
    )


@pytest.fixture
def supported_requirements() -> list[str]:
    return ["Python", "AWS", "Docker"]


@pytest.fixture
def unsupported_requirements() -> list[str]:
    return ["Kubernetes", "PhD", "10+ years experience"]


@pytest.fixture
def clean_generated_resume(master_resume: str) -> str:
    """Only rephrases what master_resume already says -- no new facts."""
    return (
        "Amara Chen\n"
        "\n"
        "Summary\n"
        "ML Engineer with hands-on experience in Python, AWS, Docker.\n"
        "\n"
        "Experience\n"
        "ML Engineer, Bramwell Analytics (2021-06 - 2024-06)\n"
        "- Automated model retraining using Python, reducing deployment failures by half\n"
        "- Deployed models to production on AWS, cutting release time by 30%\n"
        "- Built monitoring dashboards using SQL and Docker\n"
        "\n"
        "Education\n"
        "MSc Computer Science, University of Leeds (2019 - 2021)\n"
    )
