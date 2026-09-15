from pydantic import BaseModel


class ImportPreviewResponse(BaseModel):
    mapping: dict[str, str | None]
    total_rows: int
    valid_rows: int
    missing_description_rows: int
    invalid_rows: int
    preview_rows: list[dict]


class ImportBatchSummary(BaseModel):
    id: str
    original_filename: str
    uploaded_at: str
    total_rows: int
    valid_rows: int
    duplicate_rows: int
    missing_description_rows: int
    invalid_rows: int
    status: str
