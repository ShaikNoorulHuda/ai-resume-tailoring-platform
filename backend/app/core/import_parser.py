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
    # Loaded twice: data_only=True gives every formula cell's last-cached
    # computed value (what a real user sees in Excel for a genuine formula
    # like "=B2*1.1"), while data_only=False gives the raw cell content,
    # including the literal formula text for a cell with NO cached value --
    # which is exactly what an injected/programmatically-written formula
    # payload (e.g. "=cmd|'/c calc'!A1", never opened/saved in real Excel)
    # looks like. Preferring the cached value and falling back to the raw
    # text only when the cache is empty means a legitimate formula cell
    # still imports as its computed value, while an untrusted payload that
    # was never evaluated by Excel is preserved as inert literal text
    # instead of being silently dropped (data_only=True alone would return
    # None for it) or silently corrupting every real formula cell
    # (data_only=False alone would return raw formula text everywhere).
    try:
        wb_cached = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        wb_raw = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except (InvalidFileException, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise ImportParseError("The file couldn't be read as a valid .xlsx spreadsheet") from exc
    cached_rows_iter = wb_cached.active.iter_rows(values_only=True)
    raw_rows_iter = wb_raw.active.iter_rows(values_only=True)
    try:
        header_row = next(cached_rows_iter)
        next(raw_rows_iter)
    except StopIteration:
        raise ImportParseError("The spreadsheet has no data")
    headers = [str(cell) if cell is not None else "" for cell in header_row]
    rows = []
    for cached_row, raw_row in zip(cached_rows_iter, raw_rows_iter):
        resolved = [cached if cached is not None else raw for cached, raw in zip(cached_row, raw_row)]
        # Blank-row check must run on the RESOLVED values, not cached_row
        # alone -- a row where every mapped column happens to be an
        # uncached formula (cached_row is all None) still has real content
        # once the raw-text fallback is applied, and must not be silently
        # dropped as if it were empty.
        if all(cell is None for cell in resolved):
            continue
        # Bail out the moment we exceed MAX_ROWS instead of finishing the
        # full iteration first -- avoids materializing an oversized file
        # in memory just to reject it a moment later.
        if len(rows) >= MAX_ROWS:
            raise ImportParseError(f"File has more than {MAX_ROWS} rows, exceeding the {MAX_ROWS}-row limit")
        rows.append({headers[i]: ("" if resolved[i] is None else str(resolved[i])) for i in range(len(headers))})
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
