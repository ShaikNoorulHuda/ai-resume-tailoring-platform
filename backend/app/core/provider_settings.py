from sqlalchemy.orm import Session

from app.models.provider_settings import ProviderSettings


def get_or_create(db: Session, provider_id: str, kind: str) -> ProviderSettings:
    """Reads provider_settings[provider_id], creating it in-session with
    enabled=True, config=None if missing. Does NOT commit -- same
    add-without-committing convention as record_event/_upsert_one; the
    caller commits (or the row is discarded on rollback)."""
    row = db.get(ProviderSettings, provider_id)
    if row is None:
        row = ProviderSettings(id=provider_id, kind=kind, enabled=True, config=None)
        db.add(row)
    return row
