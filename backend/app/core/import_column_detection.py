import re

TARGET_FIELDS = [
    "company", "title", "location", "salary_min", "salary_max", "currency",
    "description", "url", "source_label", "employment_type", "remote_type",
    "experience", "industry", "skills", "posted_at",
]

_SYNONYMS: dict[str, list[str]] = {
    "company": ["company", "company name", "employer"],
    "title": ["job title", "job role", "role", "position", "title"],
    "location": ["location", "city", "region"],
    "salary_min": ["salary min", "min salary", "salary minimum"],
    "salary_max": ["salary max", "max salary", "salary maximum"],
    "currency": ["currency"],
    "description": ["full job description", "job description", "description", "jd", "jd text"],
    "url": ["apply url", "posting url", "url", "job url", "apply link"],
    "source_label": ["source", "job board"],
    "employment_type": ["employment type", "job type"],
    "remote_type": ["remote", "hybrid", "on-site", "work model", "remote / hybrid / on-site"],
    "experience": ["experience", "experience level"],
    "industry": ["industry"],
    "skills": ["skills"],
    "posted_at": ["date posted", "posted date"],
    # bare "salary" with no min/max qualifier reads as salary_min -- a
    # single "Salary" column most commonly holds one figure or range text.
}


def _clean(header: str) -> str:
    return re.sub(r"\s+", " ", header.strip().lower())


def detect_columns(headers: list[str]) -> dict[str, str | None]:
    """Best-effort fuzzy match: each header is compared (case/whitespace-
    insensitive) against every target field's synonym list; a header
    matches the first target field whose synonym equals or is contained in
    it (checked longest-synonym-first so "salary min" doesn't get claimed
    by the plain "salary" fallback before the more specific "min salary").
    Every field in TARGET_FIELDS is always a key in the result, possibly
    mapped to None. A header claimed by one field is never reused by
    another."""
    result: dict[str, str | None] = {field: None for field in TARGET_FIELDS}
    claimed: set[str] = set()

    ordered_fields = sorted(
        TARGET_FIELDS,
        key=lambda field: max((len(s) for s in _SYNONYMS.get(field, [])), default=0),
        reverse=True,
    )

    for field in ordered_fields:
        for header in headers:
            if header in claimed:
                continue
            cleaned = _clean(header)
            for synonym in _SYNONYMS.get(field, [field]):
                if synonym == cleaned or synonym in cleaned:
                    result[field] = header
                    claimed.add(header)
                    break
            if result[field] is not None:
                break

    # Bare "salary" (no min/max/currency qualifier) falls back to salary_min
    # only if salary_min wasn't already matched by something more specific.
    if result["salary_min"] is None:
        for header in headers:
            if header in claimed:
                continue
            if _clean(header) == "salary":
                result["salary_min"] = header
                claimed.add(header)
                break

    return result
