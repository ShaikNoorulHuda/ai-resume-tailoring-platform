import csv
import io
import zipfile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB
MAX_ROWS = 2000


class ImportParseError(Exception):
    """Raised for any condition that should surface as a clean 4xx to the
    caller -- unsupported format, oversized file, too many rows, no data,
    or a file that fails to parse. Never lets a raw openpyxl/csv exception
    escape this module."""


def _parse_xlsx(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        # data_only=False: read formulas as strings (e.g. "=cmd|'/c calc'!A1")
        # rather than trying to evaluate them. Untrusted spreadsheet content
        # must be stored as inert literal strings, never evaluated. This way,
        # formula-injection payloads survive the import→persist→export round
        # trip as harmless text, exactly like any other cell value.
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except (InvalidFileException, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise ImportParseError("The file couldn't be read as a valid .xlsx spreadsheet") from exc
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        raise ImportParseError("The spreadsheet has no data")
    headers = [str(cell) if cell is not None else "" for cell in header_row]
    rows = []
    for raw_row in rows_iter:
        if all(cell is None for cell in raw_row):
            continue
        # Bail out the moment we exceed MAX_ROWS instead of finishing the
        # full iteration first -- avoids materializing an oversized file
        # in memory just to reject it a moment later.
        if len(rows) >= MAX_ROWS:
            raise ImportParseError(f"File has more than {MAX_ROWS} rows, exceeding the {MAX_ROWS}-row limit")
        rows.append({headers[i]: ("" if raw_row[i] is None else str(raw_row[i])) for i in range(len(headers))})
    return headers, rows


def _parse_csv(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportParseError("The file couldn't be read as valid UTF-8 CSV text") from exc
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames
    if not headers:
        raise ImportParseError("The spreadsheet has no data")
    rows = []
    for row in reader:
        # Same early bail-out as _parse_xlsx: check incrementally rather
        # than materializing every row before the MAX_ROWS check.
        if len(rows) >= MAX_ROWS:
            raise ImportParseError(f"File has more than {MAX_ROWS} rows, exceeding the {MAX_ROWS}-row limit")
        rows.append({k: (v or "") for k, v in row.items()})
    return list(headers), rows


def parse_upload(filename: str, content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ImportParseError(f"File exceeds the {MAX_FILE_SIZE_BYTES // (1024*1024)}MB size limit")

    lower = filename.lower()
    if lower.endswith(".xlsx"):
        headers, rows = _parse_xlsx(content)
    elif lower.endswith(".csv"):
        headers, rows = _parse_csv(content)
    else:
        raise ImportParseError("Only .xlsx or .csv files are supported")

    if not rows:
        raise ImportParseError("The spreadsheet has no data rows")
    # NOTE: the MAX_ROWS check itself now happens inside _parse_xlsx/_parse_csv,
    # incrementally during row iteration, so an oversized file is rejected
    # before the full row list is ever materialized (see those functions).
    return headers, rows
