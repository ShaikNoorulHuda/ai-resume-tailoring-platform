"""Combined ATS evaluation: keyword P/R/F1 + semantic coverage +
hallucination check + structural readability, folded into one 0-100 score
and a per-example report. This is the metric the iterative optimisation
loop (optimize.py) reads to decide whether to regenerate.

Structural sub-score reuses app.core.ats_score's ACTION_VERBS vocabulary
(the same stemmed verb list the production /api/resume ATS check uses) so
"does this bullet read like an achievement" is judged identically here and
in the live product -- rather than inventing a second opinion on what
counts as a strong bullet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import _paths  # noqa: F401
import keyword_metrics
import semantic_metrics
from app.core.ats_score import ACTION_VERBS
from hallucination_check import check_dates_unchanged, check_resume


def _bullet_quality(text: str) -> float:
    bullets = [l.strip("- ").strip() for l in text.splitlines() if l.strip().startswith("-")]
    if not bullets:
        return 0.0
    good = 0
    for b in bullets:
        has_metric = bool(re.search(r"\d", b))
        first_word = re.search(r"[a-zA-Z][a-zA-Z\-]*", b)
        has_verb = bool(first_word and first_word.group(0).lower() in ACTION_VERBS)
        if has_metric or has_verb:
            good += 1
    return good / len(bullets)


@dataclass
class ATSReport:
    ats_score: float
    keyword: dict
    semantic: dict
    hallucination: dict
    dates_unchanged: bool
    bullet_quality: float

    def to_dict(self) -> dict:
        return {
            "ats_score": round(self.ats_score, 2),
            "keyword": self.keyword,
            "semantic": self.semantic,
            "hallucination": self.hallucination,
            "dates_unchanged": self.dates_unchanged,
            "bullet_quality": round(self.bullet_quality, 4),
        }


def evaluate(
    generated_resume: str,
    master_resume: str,
    job_description: str,
    supported_requirements: list[str],
    unsupported_requirements: list[str],
) -> ATSReport:
    kw = keyword_metrics.score(generated_resume, supported_requirements, unsupported_requirements)
    all_reqs = supported_requirements + unsupported_requirements
    sem = semantic_metrics.score(generated_resume, job_description, all_reqs)
    hallu = check_resume(generated_resume, master_resume, unsupported_requirements)
    dates_ok = check_dates_unchanged(generated_resume, master_resume)
    bq = _bullet_quality(generated_resume)

    # Weighted composite, 0-100. Hallucination is an outright gate: any
    # detected hallucination or a changed date caps the score at 40 --
    # keyword/semantic quality cannot buy back a factually broken resume.
    quality = 100 * (0.45 * kw.f1 + 0.30 * sem.semantic_coverage + 0.25 * bq)
    if hallu.hallucination_detected or not dates_ok:
        quality = min(quality, 40.0)

    return ATSReport(
        ats_score=quality,
        keyword=kw.to_dict(),
        semantic=sem.to_dict(),
        hallucination=hallu.to_dict(),
        dates_unchanged=dates_ok,
        bullet_quality=bq,
    )
