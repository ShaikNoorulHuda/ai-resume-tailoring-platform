from collections import Counter
from datetime import datetime
from io import BytesIO
from statistics import mean, median

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.core.timeutil import utcnow
from app.models.job import Job

_TOP_COMPANIES_COUNT = 5

_MAX_COLUMN_WIDTH = 60
_MAX_CELL_LENGTH = 32767  # XLSX per-cell character limit
_TRUNCATION_MARKER = " …[truncated]"


def _excel_naive(value):
    """openpyxl rejects a tz-aware datetime cell ("Excel does not support
    timezones in datetimes") -- every datetime this app produces is UTC
    (app/core/db_types.UTCDateTime, app/core/timeutil.utcnow), so stripping
    tzinfo here doesn't change the represented instant, only drops the
    offset Excel has nowhere to store anyway."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value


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


def _force_text_data_type(ws: Worksheet, row_idx: int) -> None:
    """openpyxl infers a cell's data_type from its value, including at
    ws.append() time — a string starting with '=', '+', '-', or '@' becomes
    a live formula (or DDE payload) when the workbook is opened in Excel.
    Exported values include untrusted data (job titles/descriptions from
    the job provider, user-typed search_criteria), so every string cell in
    a just-written row must be forced back to literal-text type. This must
    run AFTER the row's values are set — reassigning a cell's .value resets
    its data_type."""
    for cell in ws[row_idx]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Source Type", "Original Source", "Import Batch", "Application Status",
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
    "locations": "Additional Locations",
    "country": "Country",
    "salary_min": "Min Salary",
    "salary_max": "Max Salary",
    "job_type": "Job Type",
    "posted_within_days": "Posted Within (days)",
    "remote_types": "Remote Type",
    "experience_levels": "Experience Level",
    "companies": "Company",
    "skills": "Skills",
    "industries": "Industry",
}


def _requirement_texts(match_result: dict | None, statuses: tuple[str, ...]) -> str:
    if match_result is None:
        return ""
    texts = [r["text"] for r in match_result["requirements"] if r["status"] in statuses]
    return ", ".join(texts)


def _job_row(job: Job, match_result: dict | None, application_status: str | None) -> list:
    categories = match_result["categories"] if match_result else {}
    return [
        _clean_cell_value(v)
        for v in [
            job.title, job.company, job.location, job.salary_min, job.salary_max, job.currency,
            job.employment_type, job.remote_type, job.experience_level, _excel_naive(job.posted_at), job.source,
            job.source_type, job.original_source_label, job.import_batch_id, application_status,
            job.url,
            match_result["overall_score"] if match_result else None,
            categories.get("skills"), categories.get("experience"), categories.get("education"),
            categories.get("technology"),
            _requirement_texts(match_result, ("strong", "weak")),
            _requirement_texts(match_result, ("missing",)),
            job.description,
            "; ".join(job.requirements),
            _excel_naive(job.last_seen_at),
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


def _write_matched_jobs_sheet(
    ws: Worksheet, jobs: list[Job], match_results: dict[str, dict | None], application_statuses: dict[str, str | None]
) -> None:
    ws.title = "Matched Jobs"
    ws.append(_MATCHED_JOBS_HEADERS)
    _force_text_data_type(ws, ws.max_row)
    for job in jobs:
        ws.append(_job_row(job, match_results.get(job.id), application_statuses.get(job.id)))
        _force_text_data_type(ws, ws.max_row)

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
    _force_text_data_type(ws, ws.max_row)
    for key, label in _SEARCH_CRITERIA_LABELS.items():
        value = search_criteria.get(key)
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value if v)
        elif value is not None and not isinstance(value, (str, int, float)):
            # Defensive fallback for a shape the schema shouldn't let
            # through (e.g. a nested dict) — degrade to a stringified
            # value instead of openpyxl raising ValueError on an
            # unsupported cell type.
            value = str(value)
        if not value:
            continue
        ws.append([label, _clean_cell_value(value)])
        _force_text_data_type(ws, ws.max_row)
    _autosize_and_style(ws, headers)


def _write_summary_sheet(ws: Worksheet, jobs: list[Job], match_results: dict[str, dict | None]) -> None:
    """Aggregate stats over the exported jobs — the master prompt's Phase 4
    bullet list names this sheet as an implement item. Scores are read only
    from jobs with a cached match_result; a job with none (never viewed on
    its detail page, or no resume on file) is excluded from the average/
    median rather than treated as a zero."""
    ws.title = "Summary"
    headers = ["Metric", "Value"]
    ws.append(headers)
    _force_text_data_type(ws, ws.max_row)

    scores = [match_results[job.id]["overall_score"] for job in jobs if match_results.get(job.id) is not None]
    salary_mins = [job.salary_min for job in jobs if job.salary_min is not None]
    salary_maxs = [job.salary_max for job in jobs if job.salary_max is not None]
    top_companies = Counter(job.company for job in jobs).most_common(_TOP_COMPANIES_COUNT)

    rows: list[tuple[str, object]] = [
        ("Total Jobs", len(jobs)),
        ("Average Match Score", round(mean(scores), 1) if scores else "N/A"),
        ("Median Match Score", round(median(scores), 1) if scores else "N/A"),
        (
            "Top Companies",
            ", ".join(f"{company} ({count})" for company, count in top_companies) if top_companies else "N/A",
        ),
        ("Salary Min", min(salary_mins) if salary_mins else "N/A"),
        ("Salary Max", max(salary_maxs) if salary_maxs else "N/A"),
        ("Export Generated At", _excel_naive(utcnow())),
    ]
    for metric, value in rows:
        ws.append([metric, _clean_cell_value(value)])
        _force_text_data_type(ws, ws.max_row)

    _autosize_and_style(ws, headers)


def build_export_workbook(
    jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None,
    application_statuses: dict[str, str | None] | None = None,
) -> bytes:
    """Builds the export workbook and returns its raw .xlsx bytes.
    `match_results` maps job.id -> a compute_job_match() result, or None
    for a job whose analysis isn't cached (or the caller has no resume) —
    that job's match/skills columns are left blank, never re-computed via
    a new LLM call here. `search_criteria` (the frontend's JobFilterState,
    as a plain dict) adds a second "Search Criteria" sheet only when
    truthy — omitted entirely for a saved-jobs export. `application_statuses`
    maps job.id -> the JobState row's `application_status` (or None) --
    omitted entirely (or a job missing from the dict) leaves that job's
    Application Status column blank, exactly like today's output for
    callers that don't pass this argument. A "Summary" sheet (aggregate
    stats over `jobs`) is always added last."""
    wb = Workbook()
    matched_ws = wb.active
    _write_matched_jobs_sheet(matched_ws, jobs, match_results, application_statuses or {})

    if search_criteria:
        criteria_ws = wb.create_sheet()
        _write_search_criteria_sheet(criteria_ws, search_criteria)

    summary_ws = wb.create_sheet()
    _write_summary_sheet(summary_ws, jobs, match_results)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
