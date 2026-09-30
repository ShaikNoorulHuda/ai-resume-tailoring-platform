from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base

if TYPE_CHECKING:
    from app.models.job_description import JobDescription


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_description_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_descriptions.id"), nullable=False, index=True
    )

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    structured_profile: Mapped[dict] = mapped_column(JSON, nullable=False)
    ats_score: Mapped[dict] = mapped_column(JSON, nullable=False)
    match_result: Mapped[dict] = mapped_column(JSON, nullable=False)
    # What the tailoring referee did with the model's output: how many
    # bullets were rewritten vs kept from the source, every rejected
    # rewrite with its reason, evidenced/unevidenced JD terms. Nullable
    # because versions created before this column existed have none.
    tailoring_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The LLM-generated profile, copied here on the first user edit so
    # "reset to generated" can restore it. Null = never edited.
    generated_profile: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Pages in the stored PDF; null for versions created before this existed.
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pdf_storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    job_description: Mapped["JobDescription"] = relationship(back_populates="resume_versions")
