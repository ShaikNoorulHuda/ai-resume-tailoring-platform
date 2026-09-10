from app.core.provider_settings import get_or_create
from app.models.provider_settings import ProviderSettings


def test_get_or_create_creates_missing_row_with_defaults(db_session):
    row = get_or_create(db_session, "adzuna", "job")
    db_session.commit()
    assert row.id == "adzuna"
    assert row.kind == "job"
    assert row.enabled is True
    assert row.config is None


def test_get_or_create_returns_existing_row_unchanged(db_session):
    existing = ProviderSettings(id="anthropic", kind="llm", enabled=False, config={"model": "x"})
    db_session.add(existing)
    db_session.commit()

    row = get_or_create(db_session, "anthropic", "llm")
    assert row.enabled is False
    assert row.config == {"model": "x"}


def test_get_or_create_does_not_commit(db_session):
    get_or_create(db_session, "adzuna", "job")
    # Same add-without-committing convention as record_event/_upsert_one --
    # a caller that never commits should see nothing persisted.
    db_session.rollback()
    assert db_session.get(ProviderSettings, "adzuna") is None
