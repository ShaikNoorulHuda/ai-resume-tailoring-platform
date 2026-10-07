"""Independent post-generation fact checker (spec section 14).

Deliberately thin: app.core.evidence already implements exactly this check
(forbidden JD-only terms, invented numbers, novel tech tokens, wrong-entry
attribution) and is the SAME code the production tailoring pipeline runs
against every LLM rewrite. Re-implementing a second, slightly-different
checker here would be worse, not more rigorous -- two checkers that
disagree would just mean one of them is wrong. This module adapts that
checker's per-sentence API to whole-resume, whole-dataset scoring for
offline model evaluation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import _paths  # noqa: F401  (adds backend/ to sys.path)
from app.core.evidence import content_tokens, numbers_in, stem, tech_like_tokens


@dataclass
class HallucinationReport:
    hallucination_detected: bool
    unsupported_claims: list[str] = field(default_factory=list)
    invented_numbers: list[str] = field(default_factory=list)
    novel_tech_terms: list[str] = field(default_factory=list)
    risk_score: float = 0.0  # 0..1, fraction of unsupported-requirement mentions + invented facts

    def to_dict(self) -> dict:
        return {
            "hallucination_detected": self.hallucination_detected,
            "unsupported_claims": self.unsupported_claims,
            "modified_facts": self.invented_numbers,
            "novel_tech_terms": self.novel_tech_terms,
            "risk_score": round(self.risk_score, 4),
        }


def _requirement_mentioned(requirement: str, text: str) -> bool:
    """Same notion of "mentioned" the tailoring pipeline's grounding check
    uses: content-token overlap, not naive substring (so "Python" matching
    inside "Pythonic" doesn't false-positive, and multi-word phrases match
    even if word order/casing differs slightly).

    Checked per LINE, not over the whole document: a multi-word requirement
    like "self-service analytics" must have all its tokens co-occur in one
    bullet/sentence to count as a genuine claim. Without this, two
    unrelated bullets that each happen to contribute one of the two words
    (e.g. "...self-service access..." in one bullet, "...Analyst..." in an
    unrelated one) would wrongly count as claiming the combined phrase --
    this is also how the production check_grounded works (per-entry, not
    whole-resume)."""
    req_tokens = content_tokens(requirement)
    if not req_tokens:
        return False
    for line in text.splitlines():
        line_tokens = content_tokens(line)
        if not line_tokens:
            continue
        line_stems = {stem(t) for t in line_tokens}
        if all(t in line_tokens or stem(t) in line_stems for t in req_tokens):
            return True
    return False


def check_resume(
    generated_resume: str,
    master_resume: str,
    unsupported_requirements: list[str],
) -> HallucinationReport:
    """Ground truth is `master_resume` (the candidate's real, verified
    facts) + the known `unsupported_requirements` for this JD (skills the
    candidate does not have, computed from the synthetic dataset's exact
    ground truth, or from the live evidence-extraction pipeline in
    production). A generated resume fails if it mentions ANY unsupported
    requirement, states a number the master resume never gives, or names a
    technology/acronym the master resume never mentions."""
    claims: list[str] = []
    for req in unsupported_requirements:
        if _requirement_mentioned(req, generated_resume):
            claims.append(req)

    invented_numbers = sorted(numbers_in(generated_resume) - numbers_in(master_resume))

    master_tech = tech_like_tokens(master_resume)
    master_tokens = content_tokens(master_resume)
    generated_tech = tech_like_tokens(generated_resume)
    novel_tech = sorted(
        t for t in generated_tech
        if t not in master_tech and stem(t) not in master_tokens
    )

    total_checks = max(1, len(unsupported_requirements))
    risk = (len(claims) + 0.5 * bool(invented_numbers) + 0.5 * bool(novel_tech)) / total_checks
    risk = min(1.0, risk)

    return HallucinationReport(
        hallucination_detected=bool(claims or invented_numbers or novel_tech),
        unsupported_claims=claims,
        invented_numbers=invented_numbers,
        novel_tech_terms=novel_tech,
        risk_score=risk,
    )


_DATE_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def check_dates_unchanged(generated_resume: str, master_resume: str) -> bool:
    """A narrower, high-severity check: every 4-digit year in the
    generated resume must have existed in the master resume. Catches "10
    years of experience required" -> model silently changing a candidate's
    dates to look more senior."""
    gen_years = set(_DATE_RE.findall(generated_resume))
    master_years = set(_DATE_RE.findall(master_resume))
    return gen_years <= master_years
