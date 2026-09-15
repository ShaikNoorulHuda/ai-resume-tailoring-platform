from app.core.import_column_detection import TARGET_FIELDS, detect_columns


def test_detects_common_synonyms():
    headers = ["Company", "Job Role", "Location", "Full Job Description", "Apply URL", "Source"]
    mapping = detect_columns(headers)
    assert mapping["company"] == "Company"
    assert mapping["title"] == "Job Role"
    assert mapping["location"] == "Location"
    assert mapping["description"] == "Full Job Description"
    assert mapping["url"] == "Apply URL"
    assert mapping["source_label"] == "Source"


def test_detects_alternate_synonyms():
    headers = ["Employer", "Position", "JD Text", "Apply Link", "Job Board"]
    mapping = detect_columns(headers)
    assert mapping["company"] == "Employer"
    assert mapping["title"] == "Position"
    assert mapping["description"] == "JD Text"
    assert mapping["url"] == "Apply Link"
    assert mapping["source_label"] == "Job Board"


def test_unmatched_target_field_is_none():
    mapping = detect_columns(["Company", "Job Title"])
    assert mapping["skills"] is None


def test_every_target_field_present_in_result():
    mapping = detect_columns(["Company"])
    assert set(mapping.keys()) == set(TARGET_FIELDS)


def test_matching_is_case_and_whitespace_insensitive():
    mapping = detect_columns(["  company name  ", "JOB TITLE"])
    assert mapping["company"] == "  company name  "
    assert mapping["title"] == "JOB TITLE"
