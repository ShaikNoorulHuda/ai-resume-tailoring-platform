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


def _matches(synonym: str, cleaned: str) -> bool:
    """Word-boundary-aware containment check: `synonym` must appear in
    `cleaned` as a whole token (or contiguous run of tokens for a
    multi-word synonym), not merely as a substring. This stops a short
    synonym like "source" from matching inside an unrelated word like
    "outsourced" (no boundary between the 't' and 's'), while still
    matching "source" inside "Source" or "Job Source"."""
    return re.search(rf"\b{re.escape(synonym)}\b", cleaned) is not None


def detect_columns(headers: list[str]) -> dict[str, str | None]:
    """Best-effort fuzzy match: each header is compared (case/whitespace-
    insensitive, word-boundary-aware) against every target field's synonym
    list. For every (header, field) pair we take that field's longest
    matching synonym as the strength of that pair's match, then assign
    headers to fields greedily, strongest match first (ties broken by
    TARGET_FIELDS declaration order for determinism). This is a per-header
    best-match ranking rather than a fixed global field order, so a
    compound header like "Location (Remote/Hybrid/On-site)" -- which
    contains word-boundary matches for both "location" (len 8) and
    remote_type's "on-site" (len 7) -- resolves to whichever field matched
    more of the header's own text (location), instead of whichever field
    happened to be checked first.
    Every field in TARGET_FIELDS is always a key in the result, possibly
    mapped to None. A header claimed by one field is never reused by
    another, and a field claimed by one header is never reassigned."""
    result: dict[str, str | None] = {field: None for field in TARGET_FIELDS}
    claimed_headers: set[str] = set()
    claimed_fields: set[str] = set()

    # (match_len, field_declaration_index, field, header)
    candidates: list[tuple[int, int, str, str]] = []
    for header in headers:
        cleaned = _clean(header)
        for field_index, field in enumerate(TARGET_FIELDS):
            best_len = 0
            for synonym in _SYNONYMS.get(field, [field]):
                if _matches(synonym, cleaned):
                    best_len = max(best_len, len(synonym))
            if best_len:
                candidates.append((best_len, field_index, field, header))

    candidates.sort(key=lambda c: (-c[0], c[1]))
    for _match_len, _field_index, field, header in candidates:
        if field in claimed_fields or header in claimed_headers:
            continue
        result[field] = header
        claimed_fields.add(field)
        claimed_headers.add(header)

    # Bare "salary" (no min/max/currency qualifier) falls back to salary_min
    # only if salary_min wasn't already matched by something more specific.
    if result["salary_min"] is None:
        for header in headers:
            if header in claimed_headers:
                continue
            if _clean(header) == "salary":
                result["salary_min"] = header
                claimed_headers.add(header)
                break

    return result
