from typing import Literal

from pydantic import BaseModel, field_validator


class JobStateUpdate(BaseModel):
    state: Literal["saved", "hidden"]


_VALID_APPLICATION_STATUSES = {"applied", "interviewing", "rejected", "offer", None}


class JobApplicationUpdate(BaseModel):
    status: str | None

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value):
        if value not in _VALID_APPLICATION_STATUSES:
            raise ValueError(f"status must be one of applied/interviewing/rejected/offer/null, got {value!r}")
        return value
