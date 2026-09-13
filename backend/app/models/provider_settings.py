from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UTCDateTime
from app.core.timeutil import utcnow
from app.database import Base


class ProviderSettings(Base):
    """Exactly two rows, keyed by a fixed string id rather than a UUID --
    the set of providers is closed (one JobProvider, one LLMProvider) per
    docs/superpowers/specs/2026-09-10-phase5-provider-config-design.md's
    locked scope. Rows self-heal via app/core/provider_settings.py's
    get_or_create rather than relying on migration-time seed data, so a
    missing row (a fresh Base.metadata.create_all() test DB, or a manually
    deleted row) behaves identically to an explicitly-seeded one."""

    __tablename__ = "provider_settings"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # "adzuna" | "anthropic"
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # "job" | "llm"
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
