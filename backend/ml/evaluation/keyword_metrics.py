"""Deterministic keyword/requirement coverage: precision, recall, F1.

Ground truth for "is this requirement legitimately claimed" is the
synthetic dataset's exact supported/unsupported split (see
build_synthetic_data.py) -- not a guess. This lets us measure something a
pure LLM-judge can't give a hard number for: does the generated resume
claim exactly the requirements the candidate can support, no more and no
less.

Predicted-positive = requirement is mentioned in the generated resume
(content-token overlap, so "Python" / "python programming" / "Python,"
all count as the same requirement -- see hallucination_check._requirement_mentioned).
True-positive = predicted-positive AND requirement is in supported_requirements.
False-positive = predicted-positive AND requirement is in unsupported_requirements
  (this is the hallucination case -- claiming something you don't have).
False-negative = requirement is in supported_requirements but never mentioned
  (missed opportunity -- true experience left off the tailored resume).
"""

from __future__ import annotations

from dataclasses import dataclass

import _paths  # noqa: F401
from hallucination_check import _requirement_mentioned


@dataclass
class KeywordScore:
    precision: float
    recall: float
    f1: float
    true_positives: list[str]
    false_positives: list[str]
    false_negatives: list[str]

    def to_dict(self) -> dict:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
        }


def score(generated_resume: str, supported_requirements: list[str], unsupported_requirements: list[str]) -> KeywordScore:
    mentioned_supported = [r for r in supported_requirements if _requirement_mentioned(r, generated_resume)]
    mentioned_unsupported = [r for r in unsupported_requirements if _requirement_mentioned(r, generated_resume)]
    missed_supported = [r for r in supported_requirements if r not in mentioned_supported]

    tp = len(mentioned_supported)
    fp = len(mentioned_unsupported)
    fn = len(missed_supported)

    precision = tp / (tp + fp) if (tp + fp) else 1.0  # nothing wrongly claimed -> perfect precision
    recall = tp / (tp + fn) if (tp + fn) else 1.0  # nothing to find -> perfect recall
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    return KeywordScore(
        precision=precision,
        recall=recall,
        f1=f1,
        true_positives=mentioned_supported,
        false_positives=mentioned_unsupported,
        false_negatives=missed_supported,
    )
