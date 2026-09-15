from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base

# Only a typing-time import: at runtime, "User" is resolved from
# SQLAlchemy's shared class registry, which `app/models/__init__.py`
# guarantees is populated (with User, UserProfile, and everything else)
# before mapper configuration ever runs, regardless of which submodule
# triggered the import.
if TYPE_CHECKING:
    from app.models.user import User


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), unique=True, nullable=False)

    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    current_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_roles: Mapped[list | None] = mapped_column(JSON, nullable=True)
    years_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)
    industries: Mapped[list | None] = mapped_column(JSON, nullable=True)
    skills: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    preferred_countries: Mapped[list | None] = mapped_column(JSON, nullable=True)
    preferred_cities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    remote_preference: Mapped[str | None] = mapped_column(String(20), nullable=True)
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    job_types: Mapped[list | None] = mapped_column(JSON, nullable=True)
    work_authorization: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_career_fit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_career_fit_computed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    user: Mapped["User"] = relationship(back_populates="profile")
