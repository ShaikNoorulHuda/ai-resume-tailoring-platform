from app.core.import_normalizer import normalize_row


BASE_MAPPING = {
    "company": "Company", "title": "Job Role", "location": "Location",
    "description": "Full Job Description", "url": "Apply URL", "source_label": "Source",
}


def test_normalizes_a_complete_row():
    row = {
        "Company": "Company A", "Job Role": "AI Engineer", "Location": "London",
        "Full Job Description": "We need an AI Engineer.", "Apply URL": "https://example.com/apply",
        "Source": "Claude",
    }
    job, validation = normalize_row(row, BASE_MAPPING)
    assert validation.valid is True
    assert job.title == "AI Engineer"
    assert job.company == "Company A"
    assert job.location == "London"
    assert job.description == "We need an AI Engineer."
    assert job.url == "https://example.com/apply"
    assert job.original_source_label == "Claude"
    assert job.import_raw == {
        "original_company": "Company A", "original_title": "AI Engineer", "original_location": "London",
        "original_description": "We need an AI Engineer.", "original_url": "https://example.com/apply",
        "original_source": "Claude",
    }


def test_normalizes_remote_type_and_posted_at_when_mapped():
    mapping = {**BASE_MAPPING, "remote_type": "Remote/Hybrid/On-site", "posted_at": "Date Posted"}
    row = {
        "Company": "Company A", "Job Role": "AI Engineer", "Location": "London",
        "Full Job Description": "We need an AI Engineer.",
        "Remote/Hybrid/On-site": "remote", "Date Posted": "2024-01-15",
    }
    job, validation = normalize_row(row, mapping)
    assert validation.valid is True
    assert job.remote_type == "remote"
    assert job.posted_at is not None
    assert job.posted_at.isoformat().startswith("2024-01-15")


def test_posted_at_stays_null_for_an_ambiguous_non_iso_date():
    """Never guess -- "15/01/2024" is day/month or month/day depending on
    locale, same never-guess stance _parse_salary already takes for
    ambiguous salary text."""
    mapping = {**BASE_MAPPING, "posted_at": "Date Posted"}
    row = {
        "Company": "Company A", "Job Role": "AI Engineer",
        "Full Job Description": "JD", "Date Posted": "15/01/2024",
    }
    job, validation = normalize_row(row, mapping)
    assert job.posted_at is None


def test_remote_type_and_posted_at_are_null_when_not_mapped():
    row = {
        "Company": "Company A", "Job Role": "AI Engineer",
        "Full Job Description": "JD",
    }
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job.remote_type is None
    assert job.posted_at is None


def test_missing_title_is_invalid():
    row = {"Company": "Company A", "Job Role": "", "Full Job Description": "JD text"}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is None
    assert validation.valid is False
    assert "title" in validation.reason.lower()


def test_missing_description_imports_with_empty_description_and_a_flag():
    row = {"Company": "Company A", "Job Role": "AI Engineer", "Full Job Description": ""}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is not None
    assert job.description == ""
    assert validation.valid is True
    assert "cannot ai-match" in validation.reason.lower()
    assert "description" in validation.reason.lower()


def test_malformed_url_is_dropped_not_stored():
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD", "Apply URL": "javascript:alert(1)"}
    job, _ = normalize_row(row, BASE_MAPPING)
    assert job.url == ""


def test_malformed_url_sets_a_warning_but_row_stays_valid():
    """Regression test for review finding: a malformed/unsafe URL must be
    flagged as a non-fatal warning (row still normalizes, valid stays
    True, NormalizedJob is not None) -- distinct from the fatal
    missing-description 'reason' that marks a row unimportable."""
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD", "Apply URL": "javascript:alert(1)"}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is not None
    assert job.url == ""
    assert validation.valid is True
    assert any("url" in w.lower() for w in validation.warnings)
    assert job.import_raw["original_url"] == "javascript:alert(1)"


def test_missing_url_is_dropped_not_stored():
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, _ = normalize_row(row, BASE_MAPPING)
    assert job.url == ""


def test_missing_url_does_not_set_a_warning():
    """A URL column that's simply empty in the source (never provided) is
    not warning-worthy -- only a URL-like value that got rejected is."""
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, validation = normalize_row(row, BASE_MAPPING)
    assert job is not None
    assert validation.warnings == []


def test_salary_text_is_parsed_when_unambiguous():
    mapping = {**BASE_MAPPING, "salary_min": "Salary Min", "salary_max": "Salary Max", "currency": "Currency"}
    row = {
        "Job Role": "AI Engineer", "Full Job Description": "JD",
        "Salary Min": "£50,000", "Salary Max": "£65,000", "Currency": "GBP",
    }
    job, _ = normalize_row(row, mapping)
    assert job.salary_min == 50000
    assert job.salary_max == 65000
    assert job.currency == "GBP"


def test_salary_left_null_when_ambiguous():
    mapping = {**BASE_MAPPING, "salary_min": "Salary"}
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD", "Salary": "Competitive"}
    job, _ = normalize_row(row, mapping)
    assert job.salary_min is None


def test_ignored_column_never_reaches_the_job():
    mapping = {**BASE_MAPPING, "company": None}
    row = {"Company": "Company A", "Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, _ = normalize_row(row, mapping)
    assert job.company == ""
