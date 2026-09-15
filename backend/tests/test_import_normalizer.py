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


def test_missing_url_is_dropped_not_stored():
    row = {"Job Role": "AI Engineer", "Full Job Description": "JD"}
    job, _ = normalize_row(row, BASE_MAPPING)
    assert job.url == ""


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
