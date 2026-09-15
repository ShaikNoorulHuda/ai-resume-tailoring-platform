from datetime import datetime, timezone
from io import BytesIO

from openpyxl import load_workbook

from app.core.job_export import build_export_workbook
from app.models.job import Job

_MATCHED_JOBS_HEADERS = [
    "Job Title", "Company", "Location", "Salary Min", "Salary Max", "Currency",
    "Employment Type", "Remote Type", "Experience Level", "Posted Date", "Source",
    "Source Type", "Original Source", "Import Batch", "Application Status",
    "Job URL", "Match Score", "Skills Match %", "Experience Match %", "Education Match %",
    "Technology Match %", "Matching Skills", "Missing Skills", "Full Job Description",
    "Job Requirements", "Last Seen Date",
]

_MATCH_RESULT = {
    "overall_score": 82,
    "categories": {"skills": 90, "experience": 80, "education": 100, "technology": 70},
    "requirements": [
        {"text": "Python", "category": "skills", "status": "strong"},
        {"text": "Kubernetes", "category": "technology", "status": "missing"},
    ],
}


def _job(job_id="job-1", **overrides):
    defaults = dict(
        id=job_id, source="adzuna", external_id=job_id, title="Senior Engineer", company="Acme",
        location="London", salary_min=50000.0, salary_max=70000.0, currency="GBP",
        employment_type="full_time", remote_type="remote", experience_level="senior",
        description="Build things with Python.", requirements=["3+ years Python"], skills=["Python"],
        url="https://example.com/1",
    )
    defaults.update(overrides)
    return Job(**defaults)


def test_matched_and_summary_sheets_present_when_no_search_criteria():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    assert wb.sheetnames == ["Matched Jobs", "Summary"]


def test_search_criteria_sheet_added_when_criteria_present():
    content = build_export_workbook([_job()], {"job-1": None}, {"keywords": "Data Scientist"})
    wb = load_workbook(BytesIO(content))
    assert wb.sheetnames == ["Matched Jobs", "Search Criteria", "Summary"]


def test_matched_jobs_header_row_matches_spec_order():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert [c.value for c in ws[1]] == _MATCHED_JOBS_HEADERS


def test_job_row_values_without_match_result():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert row[0] == "Senior Engineer"
    assert row[1] == "Acme"
    assert row[5] == "GBP"
    assert row[16] is None  # Match Score blank when uncached
    assert row[21] is None  # Matching Skills blank (openpyxl round-trips "" as None)
    assert row[22] is None  # Missing Skills blank (openpyxl round-trips "" as None)


def test_job_row_values_with_match_result():
    content = build_export_workbook([_job()], {"job-1": _MATCH_RESULT}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert row[16] == 82  # Match Score
    assert row[17] == 90  # Skills Match %
    assert row[18] == 80  # Experience Match %
    assert row[19] == 100  # Education Match %
    assert row[20] == 70  # Technology Match %
    assert row[21] == "Python"  # Matching Skills (strong/weak)
    assert row[22] == "Kubernetes"  # Missing Skills


def test_matched_jobs_sheet_includes_import_and_application_columns():
    job = _job(source_type="external_excel", original_source_label="Claude", import_batch_id="batch-1")
    content = build_export_workbook([job], {"job-1": None}, None, application_statuses={"job-1": "applied"})
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    assert "Source Type" in headers
    assert "Original Source" in headers
    assert "Import Batch" in headers
    assert "Application Status" in headers
    row = next(ws.iter_rows(min_row=2, max_row=2, values_only=True))
    row_dict = dict(zip(headers, row))
    assert row_dict["Source Type"] == "external_excel"
    assert row_dict["Original Source"] == "Claude"
    assert row_dict["Application Status"] == "applied"


def test_matched_jobs_sheet_defaults_application_status_blank_when_not_provided():
    job = _job()
    content = build_export_workbook([job], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    row = next(ws.iter_rows(min_row=2, max_row=2, values_only=True))
    row_dict = dict(zip(headers, row))
    assert row_dict["Application Status"] is None


def test_frozen_panes_and_autofilter_cover_full_range():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:Z2"


def test_date_columns_are_real_dates_not_strings():
    content = build_export_workbook(
        [_job(posted_at=datetime(2026, 9, 1), last_seen_at=datetime(2026, 9, 5))], {"job-1": None}, None
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    posted_cell = ws.cell(row=2, column=10)
    last_seen_cell = ws.cell(row=2, column=26)
    assert isinstance(posted_cell.value, datetime)
    assert isinstance(last_seen_cell.value, datetime)


def test_tz_aware_dates_do_not_crash_openpyxl():
    # Phase 6 Spec 3 made every model datetime tz-aware on read (see
    # app/core/db_types.UTCDateTime); openpyxl hard-rejects a tz-aware
    # datetime cell ("Excel does not support timezones in datetimes"), so
    # a job read from the DB (posted_at/last_seen_at now tz-aware) would
    # crash this export without _excel_naive stripping tzinfo first.
    content = build_export_workbook(
        [_job(
            posted_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
            last_seen_at=datetime(2026, 9, 5, tzinfo=timezone.utc),
        )],
        {"job-1": None}, None,
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    posted_cell = ws.cell(row=2, column=10)
    last_seen_cell = ws.cell(row=2, column=26)
    assert isinstance(posted_cell.value, datetime)
    assert posted_cell.value.tzinfo is None
    assert isinstance(last_seen_cell.value, datetime)
    assert last_seen_cell.value.tzinfo is None


def test_search_criteria_sheet_omits_empty_fields_and_labels_correctly():
    content = build_export_workbook(
        [_job()], {"job-1": None},
        {"keywords": "Data Scientist", "location": "", "job_type": ["full_time", ""], "country": "gb"},
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Search Criteria"]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    assert rows == [["Keywords", "Data Scientist"], ["Country", "gb"], ["Job Type", "full_time"]]


def test_search_criteria_sheet_stringifies_a_nested_dict_value_instead_of_crashing():
    """Defensive fallback for a malformed shape the schema shouldn't let
    through the API (e.g. a nested dict) — build_export_workbook itself
    must never raise; it degrades to a stringified value. Previously
    openpyxl raised ValueError trying to write a dict as a cell value."""
    content = build_export_workbook([_job()], {"job-1": None}, {"keywords": {"a": 1}})
    wb = load_workbook(BytesIO(content))
    ws = wb["Search Criteria"]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    assert rows == [["Keywords", "{'a': 1}"]]


def test_search_criteria_sheet_stringifies_list_of_dicts_instead_of_crashing():
    """Previously `", ".join(v for v in value if v)` raised TypeError on a
    list containing a non-string (dict) item."""
    content = build_export_workbook([_job()], {"job-1": None}, {"keywords": [{"a": 1}]})
    wb = load_workbook(BytesIO(content))
    ws = wb["Search Criteria"]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    assert rows == [["Keywords", "{'a': 1}"]]


def test_search_criteria_sheet_includes_remote_type_label():
    """remote_types is now a real backend-search filter (JobFilterState /
    JobSearchParams), not client-side-only state -- the frontend passes it
    straight through into search_criteria at export time."""
    content = build_export_workbook(
        [_job()], {"job-1": None}, {"keywords": "Data Scientist", "remote_types": ["remote"]},
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Search Criteria"]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    assert rows == [["Keywords", "Data Scientist"], ["Remote Type", "remote"]]


def test_multiple_jobs_produce_multiple_rows():
    content = build_export_workbook([_job("job-1"), _job("job-2", title="Data Scientist")], {}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    assert ws.max_row == 3  # header + 2 jobs
    assert ws.cell(row=3, column=1).value == "Data Scientist"


def test_illegal_control_characters_are_stripped_not_crashed_on():
    content = build_export_workbook(
        [_job(description="Build \x0b things \x1f now", title="Role\x00Name")], {"job-1": None}, None
    )
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert row[0] == "RoleName"
    assert row[23] == "Build  things  now"


def test_cell_values_longer_than_xlsx_limit_are_truncated():
    long_description = "x" * 40000
    content = build_export_workbook([_job(description=long_description)], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Matched Jobs"]
    row = [c.value for c in ws[2]]
    assert len(row[23]) == 32767
    assert row[23].endswith(" …[truncated]")


def test_formula_like_strings_round_trip_as_literal_text_not_formulas():
    """Untrusted data (provider-sourced title/description, user-typed
    search_criteria) can carry a leading '=', '+', '-' or '@' — openpyxl's
    default type inference would turn that into a live formula when opened
    in Excel. Every string cell must be forced back to literal-text type
    (data_type == 's') after its value is set."""
    content = build_export_workbook(
        [_job(title="=1+1", description="=cmd|' /C calc'!A1")],
        {"job-1": None},
        {"keywords": '=HYPERLINK("http://evil")'},
    )
    wb = load_workbook(BytesIO(content))

    matched_ws = wb["Matched Jobs"]
    title_cell = matched_ws.cell(row=2, column=1)
    description_cell = matched_ws.cell(row=2, column=24)
    assert title_cell.value == "=1+1"
    assert title_cell.data_type == "s"
    assert description_cell.value == "=cmd|' /C calc'!A1"
    assert description_cell.data_type == "s"

    criteria_ws = wb["Search Criteria"]
    criteria_cell = criteria_ws.cell(row=2, column=2)
    assert criteria_cell.value == '=HYPERLINK("http://evil")'
    assert criteria_cell.data_type == "s"


def _summary_rows(content: bytes) -> dict:
    wb = load_workbook(BytesIO(content))
    ws = wb["Summary"]
    return {row[0].value: row[1].value for row in ws.iter_rows(min_row=2)}


def test_summary_sheet_stats_over_a_fixed_set_of_jobs():
    jobs = [
        _job("job-1", company="Acme", salary_min=50000.0, salary_max=70000.0),
        _job("job-2", company="Acme", title="Data Scientist", salary_min=60000.0, salary_max=80000.0),
        _job("job-3", company="Globex", title="ML Engineer", salary_min=None, salary_max=None),
    ]
    match_results = {
        "job-1": {**_MATCH_RESULT, "overall_score": 80},
        "job-2": {**_MATCH_RESULT, "overall_score": 90},
        "job-3": None,  # excluded from average/median
    }
    content = build_export_workbook(jobs, match_results, None)
    rows = _summary_rows(content)

    assert rows["Total Jobs"] == 3
    assert rows["Average Match Score"] == 85  # mean(80, 90), job-3 excluded
    assert rows["Median Match Score"] == 85  # median(80, 90), job-3 excluded
    assert rows["Top Companies"] == "Acme (2), Globex (1)"
    assert rows["Salary Min"] == 50000.0
    assert rows["Salary Max"] == 80000.0
    assert rows["Export Generated At"] is not None


def test_summary_sheet_on_empty_job_list_does_not_crash():
    content = build_export_workbook([], {}, None)
    rows = _summary_rows(content)

    assert rows["Total Jobs"] == 0
    assert rows["Average Match Score"] == "N/A"
    assert rows["Median Match Score"] == "N/A"
    assert rows["Top Companies"] == "N/A"
    assert rows["Salary Min"] == "N/A"
    assert rows["Salary Max"] == "N/A"


def test_summary_sheet_reuses_autosize_and_freeze_panes_style():
    content = build_export_workbook([_job()], {"job-1": None}, None)
    wb = load_workbook(BytesIO(content))
    ws = wb["Summary"]
    assert ws.freeze_panes == "A2"
    assert [c.value for c in ws[1]] == ["Metric", "Value"]
