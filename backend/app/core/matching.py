import re

SYNONYMS = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "k8s": "kubernetes",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "db": "database",
    "aws": "amazon web services",
    "gcp": "google cloud platform",
    "nlp": "natural language processing",
    "oop": "object oriented programming",
    "api": "application programming interface",
    "ui": "user interface",
    "ux": "user experience",
    "sql": "structured query language",
    "nosql": "non relational database",
    "vm": "virtual machine",
    "cv": "computer vision",
    "llm": "large language model",
}


def _normalize(s: str) -> str:
    cleaned = s.strip().lower()
    return SYNONYMS.get(cleaned, cleaned)


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def _status(jd_term: str, resume_terms: set[str]) -> str:
    norm = _normalize(jd_term)
    if norm in resume_terms:
        return "strong"
    jd_tokens = _tokens(norm)
    for resume_term in resume_terms:
        if norm in resume_term or resume_term in norm:
            return "weak"
        if jd_tokens & _tokens(resume_term):
            return "weak"
    return "missing"


def _score_terms(
    jd_terms: list[str],
    resume_terms: set[str],
    weight_map: dict[str, float] | None,
    category: str,
) -> tuple[float, list[dict]]:
    if not jd_terms:
        return 100.0, []

    total_weight = 0.0
    matched_weight = 0.0
    requirements = []
    for term in jd_terms:
        weight = (weight_map or {}).get(term, 1.0)
        total_weight += weight
        status = _status(term, resume_terms)
        if status == "strong":
            matched_weight += weight
        elif status == "weak":
            matched_weight += weight * 0.5
        requirements.append({"text": term, "category": category, "status": status})

    score = (matched_weight / total_weight) * 100 if total_weight else 100.0
    return round(score, 10), requirements
