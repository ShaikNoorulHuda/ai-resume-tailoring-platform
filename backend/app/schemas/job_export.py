from typing import Any

from pydantic import BaseModel, Field


class JobExportRequest(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=200)
    search_criteria: dict[str, Any] | None = None
