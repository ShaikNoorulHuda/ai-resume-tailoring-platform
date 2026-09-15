from dataclasses import dataclass, field
import re

from app.schemas.job import NormalizedJob

_URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
_SALARY_CLEAN_PATTERN = re.compile(r"[£$€,\s]")
_NUMERIC_PATTERN = re.compile(r"^\d+(\.\d+)?$")


@dataclass
class RowValidation:
    """`reason` is reserved for the fatal condition that makes a row
    unimportable (`valid=False`, `NormalizedJob` is None) or for the
    existing non-fatal "can't AI-match" note when description is missing.
    `warnings` carries additional non-fatal flags that do NOT affect
    `valid` or drop the row -- e.g. a malformed/rejected URL that was
    blanked but shouldn't silently disappear from the caller's view."""

    valid: bool
    reason: str | None = None
    warnings: list[str] = field(default_factory=list)


def _get(row: dict[str, str], mapping: dict[str, str | None], field: str) -> str:
    column = mapping.get(field)
    if not column:
        return ""
    return (row.get(column) or "").strip()


def _parse_salary(raw: str) -> float | None:
    if not raw:
        return None
    cleaned = _SALARY_CLEAN_PATTERN.sub("", raw)
    if _NUMERIC_PATTERN.match(cleaned):
        return float(cleaned)
    return None  # never guess -- ambiguous text ("Competitive", a range) stays null


def _clean_url(raw: str) -> str:
    if raw and _URL_PATTERN.match(raw.strip()):
        return raw.strip()
    return ""  # missing or malformed (javascript:, data:, etc.) -- never stored, never a clickable href


def normalize_row(row: dict[str, str], mapping: dict[str, str | None]) -> tuple[NormalizedJob | None, RowValidation]:
    title = _get(row, mapping, "title")
    if not title:
        return None, RowValidation(valid=False, reason="Missing job title")

    description = _get(row, mapping, "description")
    company = _get(row, mapping, "company")
    location = _get(row, mapping, "location")
    raw_url = _get(row, mapping, "url")
    url = _clean_url(raw_url)
    source_label = _get(row, mapping, "source_label") or None

    warnings: list[str] = []
    if raw_url and not url:
        # The source had a URL-like value but _clean_url rejected it
        # (malformed/unsafe scheme) -- flag it as a non-fatal warning
        # rather than silently dropping it with no trace. A row with no
        # URL at all in the source is not warning-worthy.
        warnings.append("URL was malformed or unsafe and was dropped")

    job = NormalizedJob(
        external_id="",  # assigned by the caller once persisted (Task 4) -- not derivable from row content alone
        title=title,
        company=company,
        location=location,
        description=description,
        url=url,
        salary_min=_parse_salary(_get(row, mapping, "salary_min")),
        salary_max=_parse_salary(_get(row, mapping, "salary_max")),
        currency=_get(row, mapping, "currency") or None,
        employment_type=_get(row, mapping, "employment_type") or None,
        skills=[s.strip() for s in _get(row, mapping, "skills").split(",") if s.strip()],
        original_source_label=source_label,
        import_raw={
            "original_company": company,
            "original_title": title,
            "original_location": location,
            "original_description": description,
            "original_url": raw_url,  # the raw text, even if _clean_url rejected it
            "original_source": source_label,
        },
    )

    if not description:
        return job, RowValidation(valid=True, reason="Cannot AI-match — Job Description missing", warnings=warnings)
    return job, RowValidation(valid=True, reason=None, warnings=warnings)
