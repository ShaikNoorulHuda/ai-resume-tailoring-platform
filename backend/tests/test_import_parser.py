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


def test_rejects_empty_spreadsheet():
    with pytest.raises(ImportParseError, match="no data"):
        parse_upload("jobs.xlsx", _xlsx_bytes([["Company", "Job Role"]]))


def test_rejects_corrupt_file():
    with pytest.raises(ImportParseError, match="couldn't be read"):
        parse_upload("jobs.xlsx", b"not a real xlsx file")
