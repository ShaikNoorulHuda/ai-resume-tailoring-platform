from pydantic import BaseModel, Field


class JobExportRequest(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=200)
    # Matches the shape frontend's JobFilterState (src/lib/jobFilters.ts)
    # and the export's Remote Type addition actually produce — a flat
    # mapping of scalar or list-of-string values. Anything else (a nested
    # dict, a list of dicts, ...) is rejected here as a 422 rather than
    # reaching job_export.py's sheet-writing code, which previously raised
    # an unhandled ValueError/TypeError (a 500) on such shapes.
    search_criteria: dict[str, str | list[str] | int | float | None] | None = None
