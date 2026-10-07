"""Embedding-based semantic coverage: does the generated resume actually
*represent* each JD requirement, not just contain its literal keyword.

Model: sentence-transformers/all-MiniLM-L6-v2 -- 22M params, ~90MB, CPU-fast
(no GPU needed for eval, keeps this independent of whatever GPU the LoRA
training run is using). Chosen over a Qwen embedding model because this
project already has sentence-transformers installed and MiniLM is the
standard, well-validated baseline for short-text semantic similarity; a
bigger embedding model would cost more eval time for no measurable gain on
short requirement phrases.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL_NAME, device="cpu")


@dataclass
class SemanticScore:
    overall_similarity: float
    requirement_similarities: dict[str, float]
    semantic_coverage: float  # fraction of requirements with similarity >= threshold

    def to_dict(self) -> dict:
        return {
            "overall_similarity": round(self.overall_similarity, 4),
            "requirement_similarities": {k: round(v, 4) for k, v in self.requirement_similarities.items()},
            "semantic_coverage": round(self.semantic_coverage, 4),
        }


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def score(generated_resume: str, job_description: str, requirements: list[str], threshold: float = 0.35) -> SemanticScore:
    model = _model()
    resume_emb = model.encode(generated_resume, normalize_embeddings=False)
    jd_emb = model.encode(job_description, normalize_embeddings=False)
    overall = cosine(resume_emb, jd_emb)

    req_sims: dict[str, float] = {}
    if requirements:
        req_embs = model.encode(requirements, normalize_embeddings=False)
        # Chunk the resume into lines so a requirement can match its best
        # supporting bullet rather than being diluted by the whole document.
        lines = [l.strip() for l in generated_resume.splitlines() if l.strip()]
        line_embs = model.encode(lines, normalize_embeddings=False) if lines else np.zeros((0, resume_emb.shape[0]))
        for req, req_emb in zip(requirements, req_embs):
            best = max((cosine(req_emb, le) for le in line_embs), default=0.0)
            req_sims[req] = best

    coverage = (sum(1 for v in req_sims.values() if v >= threshold) / len(req_sims)) if req_sims else 0.0

    return SemanticScore(overall_similarity=overall, requirement_similarities=req_sims, semantic_coverage=coverage)
