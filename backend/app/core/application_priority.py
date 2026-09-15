def priority_for_score(overall_score: int) -> str:
    """Deterministic band from compute_job_match's own overall_score --
    no new LLM call, no hiring-probability claim. Labeled "Application
    Priority" in the UI with a tooltip stating this explicitly."""
    if overall_score >= 85:
        return "Apply First"
    if overall_score >= 70:
        return "Strong Match"
    if overall_score >= 55:
        return "Consider"
    if overall_score >= 40:
        return "Stretch"
    return "Low Match"
