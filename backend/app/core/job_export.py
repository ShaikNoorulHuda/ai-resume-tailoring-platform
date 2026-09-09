from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.models.job import Job

_MAX_COLUMN_WIDTH = 60
_MAX_CELL_LENGTH = 32767  # XLSX per-cell character limit
_TRUNCATION_MARKER = " …[truncated]"


def _clean_cell_value(value):
    """Strips characters openpyxl rejects (IllegalCharacterError) and truncates
    to the XLSX per-cell character limit, appending a visible marker when it
    does — "Full JD export" is a named deliverable, so silent truncation
    would be misleading. Non-string values (None, numbers, datetimes) pass
    through unchanged."""
    if isinstance(value, str):
        cleaned = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(cleaned) > _MAX_CELL_LENGTH:
            return cleaned[: _MAX_CELL_LENGTH - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER
        return cleaned
    return value


_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Job URL", "Match Score", "Skills Match %", "Experience Match %", "Education Match %",
    "Technology Match %", "Matching Skills", "Missing Skills", "Full Job Description",
    "Job Requirements", "Last Seen Date",
]

_WRAP_COLUMNS = {"Matching Skills", "Missing Skills", "Full Job Description", "Job Requirements"}
_DATE_COLUMNS = {"Posted Date", "Last Seen Date"}

# Order here is the row order in the Search Criteria sheet — matches the
# fields frontend's JobFilterState (src/lib/jobFilters.ts) actually holds.
_SEARCH_CRITERIA_LABELS = {
    "keywords": "Keywords",
    "location": "Location",
    "country": "Country",
    "salary_min": "Min Salary",
    "salary_max": "Max Salary",
    "job_type": "Job Type",
    "posted_within_days": "Posted Within (days)",
}


def _requirement_texts(match_result: dict | None, statuses: tuple[str, ...]) -> str:
    if match_result is None:
        return ""
    texts = [r["text"] for r in match_result["requirements"] if r["status"] in statuses]
    return ", ".join(texts)


def _job_row(job: Job, match_result: dict | None) -> list:
    categories = match_result["categories"] if match_result else {}
    return [
        _clean_cell_value(v)
        for v in [
            job.title, job.company, job.location, job.salary_min, job.salary_max, job.currency,
            job.employment_type, job.remote_type, job.experience_level, job.posted_at, job.source,
            job.url,
            match_result["overall_score"] if match_result else None,
            categories.get("skills"), categories.get("experience"), categories.get("education"),
            categories.get("technology"),
            _requirement_texts(match_result, ("strong", "weak")),
            _requirement_texts(match_result, ("missing",)),
            job.description,
            "; ".join(job.requirements),
            job.last_seen_at,
        ]
    ]


def _autosize_and_style(ws: Worksheet, headers: list[str]) -> None:
    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(headers))
    ws.auto_filter.ref = f"A1:{last_col_letter}{ws.max_row}"

    for cell in ws[1]:
        cell.font = Font(bold=True)

    for col_index, header in enumerate(headers, start=1):
        col_letter = get_column_letter(col_index)
        max_len = len(header)
        for row in ws.iter_rows(min_col=col_index, max_col=col_index, min_row=2):
            value = row[0].value
            if value is not None:
                max_len = max(max_len, len(str(value)))
            if header in _WRAP_COLUMNS:
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[col_letter].width = min(max_len + 2, _MAX_COLUMN_WIDTH)


def _write_matched_jobs_sheet(ws: Worksheet, jobs: list[Job], match_results: dict[str, dict | None]) -> None:
    ws.title = "Matched Jobs"
    ws.append(_MATCHED_JOBS_HEADERS)
    for job in jobs:
        ws.append(_job_row(job, match_results.get(job.id)))

    for header_index, header in enumerate(_MATCHED_JOBS_HEADERS, start=1):
        if header not in _DATE_COLUMNS:
            continue
        for row in ws.iter_rows(min_col=header_index, max_col=header_index, min_row=2):
            if row[0].value is not None:
                row[0].number_format = "yyyy-mm-dd"

    _autosize_and_style(ws, _MATCHED_JOBS_HEADERS)


def _write_search_criteria_sheet(ws: Worksheet, search_criteria: dict) -> None:
    ws.title = "Search Criteria"
    headers = ["Filter", "Value"]
    ws.append(headers)
    for key, label in _SEARCH_CRITERIA_LABELS.items():
        value = search_criteria.get(key)
        if isinstance(value, list):
            value = ", ".join(v for v in value if v)
        if not value:
            continue
        ws.append([label, _clean_cell_value(value)])
    _autosize_and_style(ws, headers)


def build_export_workbook(
    jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None
) -> bytes:
    """Builds the export workbook and returns its raw .xlsx bytes.
    `match_results` maps job.id -> a compute_job_match() result, or None
    for a job whose analysis isn't cached (or the caller has no resume) —
    that job's match/skills columns are left blank, never re-computed via
    a new LLM call here. `search_criteria` (the frontend's JobFilterState,
    as a plain dict) adds a second "Search Criteria" sheet only when
    truthy — omitted entirely for a saved-jobs export."""
    wb = Workbook()
    matched_ws = wb.active
    _write_matched_jobs_sheet(matched_ws, jobs, match_results)

    if search_criteria:
        criteria_ws = wb.create_sheet()
        _write_search_criteria_sheet(criteria_ws, search_criteria)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
