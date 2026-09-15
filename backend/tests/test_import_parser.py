import pytest
from openpyxl import Workbook
from io import BytesIO

from app.core.import_parser import MAX_FILE_SIZE_BYTES, MAX_ROWS, ImportParseError, parse_upload


def _xlsx_bytes(rows: list[list[str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parses_xlsx_headers_and_rows():
    content = _xlsx_bytes([
        ["Company", "Job Role", "Location"],
        ["Company A", "AI Engineer", "London"],
        ["Company B", "ML Engineer", "Edinburgh"],
    ])
    headers, rows = parse_upload("jobs.xlsx", content)
    assert headers == ["Company", "Job Role", "Location"]
    assert rows == [
        {"Company": "Company A", "Job Role": "AI Engineer", "Location": "London"},
        {"Company": "Company B", "Job Role": "ML Engineer", "Location": "Edinburgh"},
    ]


def test_parses_csv_headers_and_rows():
    content = b"Company,Job Role,Location\r\nCompany A,AI Engineer,London\r\n"
    headers, rows = parse_upload("jobs.csv", content)
    assert headers == ["Company", "Job Role", "Location"]
    assert rows == [{"Company": "Company A", "Job Role": "AI Engineer", "Location": "London"}]


def test_rejects_unsupported_extension():
    with pytest.raises(ImportParseError, match="xlsx or .csv"):
        parse_upload("jobs.txt", b"whatever")


def test_rejects_oversized_file():
    with pytest.raises(ImportParseError, match="size"):
        parse_upload("jobs.csv", b"x" * (MAX_FILE_SIZE_BYTES + 1))


def test_rejects_too_many_rows():
    rows = [["Company", "Job Role"]] + [["C", "T"] for _ in range(MAX_ROWS + 1)]
    with pytest.raises(ImportParseError, match="rows"):
        parse_upload("jobs.xlsx", _xlsx_bytes(rows))


def test_rejects_too_many_rows_for_csv():
    header = "Company,Job Role\r\n"
    body = "C,T\r\n" * (MAX_ROWS + 1)
    with pytest.raises(ImportParseError, match="rows"):
        parse_upload("jobs.csv", (header + body).encode())


def test_row_limit_is_checked_incrementally_not_after_full_materialization(monkeypatch):
    """Regression test for review finding: the MAX_ROWS check must happen
    inside the row-accumulation loop (raising as soon as the count is
    exceeded), not after the full row list has been built. We prove the
    loop stops early by counting how many rows are actually pulled from
    the CSV reader: for a CSV with MAX_ROWS * 50 data rows, a "check after
    full materialization" implementation would pull and build dicts for
    all of them before ever checking the limit; an incremental
    implementation stops pulling rows as soon as it crosses MAX_ROWS.
    """
    import csv as csv_module
    import app.core.import_parser as import_parser_module

    call_count = 0
    RealDictReader = csv_module.DictReader

    class CountingDictReader(RealDictReader):
        def __next__(self):
            nonlocal call_count
            call_count += 1
            return super().__next__()

    monkeypatch.setattr(import_parser_module.csv, "DictReader", CountingDictReader)

    header = "Company,Job Role\r\n"
    body = "C,T\r\n" * (MAX_ROWS * 50)
    content = (header + body).encode()

    with pytest.raises(ImportParseError, match="rows"):
        import_parser_module.parse_upload("jobs.csv", content)

    assert call_count <= MAX_ROWS + 1, (
        f"expected at most {MAX_ROWS + 1} rows pulled from the reader before bail-out, got {call_count} "
        "-- row limit is being checked after full materialization, not incrementally"
    )


def test_rejects_empty_spreadsheet():
    with pytest.raises(ImportParseError, match="no data"):
        parse_upload("jobs.xlsx", _xlsx_bytes([["Company", "Job Role"]]))


def test_rejects_corrupt_file():
    with pytest.raises(ImportParseError, match="couldn't be read"):
        parse_upload("jobs.xlsx", b"not a real xlsx file")
