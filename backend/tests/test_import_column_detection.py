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


def test_compound_header_resolves_to_the_stronger_match_not_remote_type():
    """Regression test for review finding: 'Location (Remote/Hybrid/On-site)'
    contains word-boundary matches for both location ("location", len 8)
    and remote_type ("on-site", len 7). The header's dominant content is
    location, so location must win the header -- not remote_type."""
    headers = ["Location (Remote/Hybrid/On-site)"]
    mapping = detect_columns(headers)
    assert mapping["location"] == "Location (Remote/Hybrid/On-site)"
    assert mapping["remote_type"] is None


def test_outsourced_does_not_falsely_match_source():
    """Regression test for review finding: substring containment let
    "source" match inside "Outsourced". Word-boundary matching must
    reject this while a real "Source" header still matches."""
    mapping = detect_columns(["Outsourced", "Source"])
    assert mapping["source_label"] == "Source"
