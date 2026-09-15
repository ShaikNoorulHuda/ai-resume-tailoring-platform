from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class BulkOperation(Base):
    """Progress-tracking row for a background analyze-all or tailor-bulk
    run (app/core/bulk_ops.py). Shared shape for both op_types rather than
    two parallel progress schemas."""

    __tablename__ = "bulk_operations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    op_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "analyze" | "tailor"
    job_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")  # running|done
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_job_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
