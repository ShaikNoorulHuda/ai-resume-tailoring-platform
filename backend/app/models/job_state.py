from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class JobState(Base):
    """A user's saved/hidden decision on one (canonical) job, plus their
    application-tracking status for it. Save and hide are mutually
    exclusive — one row per (user_id, job_id); `state` holds "saved" or
    "hidden". Neutral (never decided, or cleared back to neutral) is
    represented by `state=None`, not a third stored string -- a row can
    exist purely to carry `application_status` for a job the user never
    saved/hid (e.g. applied directly from search results)."""

    __tablename__ = "job_states"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_job_states_user_job"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=False, index=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)  # "saved" | "hidden" | None
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    application_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # applied|interviewing|rejected|offer
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
