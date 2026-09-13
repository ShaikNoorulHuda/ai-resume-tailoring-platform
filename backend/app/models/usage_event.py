from datetime import datetime
import uuid

from sqlalchemy import Boolean, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class UsageEvent(Base):
    """Records volume/health for things nothing else persists: job
    searches, job exports, and LLM requests. Deliberately does NOT
    duplicate what's already countable elsewhere — resume uploads (Resume
    rows), resumes generated (ResumeVersion rows), and user counts
    (User.created_at/last_login_at) are queried directly by later specs
    rather than mirrored here. Shape mirrors AuditLog (app/models/audit.py)
    on purpose: same id/user_id/JSON-meta/created_at pattern."""

    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # "llm_request" | "job_search" | "job_export" | "provider_test"
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)  # "anthropic" | "adzuna"
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
