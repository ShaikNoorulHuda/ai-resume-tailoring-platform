import pytest

import app.core.provider_settings as provider_settings_module
from app.core.provider_settings import active_job_provider_id, active_llm_provider_id, get_or_create
from app.models.provider_settings import ProviderSettings


@pytest.mark.parametrize(
    ("ai_provider", "expected"),
    [("anthropic", "anthropic"), ("ollama", "ollama"), ("demo", "demo-ai"), ("something-else", "anthropic")],
)
def test_active_llm_provider_id_follows_ai_provider_setting(monkeypatch, ai_provider, expected):
    monkeypatch.setattr(provider_settings_module.settings, "AI_PROVIDER", ai_provider)
    assert active_llm_provider_id() == expected


@pytest.mark.parametrize(
    ("job_provider", "expected"), [("adzuna", "adzuna"), ("demo", "demo-jobs"), ("something-else", "adzuna")]
)
def test_active_job_provider_id_follows_job_provider_setting(monkeypatch, job_provider, expected):
    monkeypatch.setattr(provider_settings_module.settings, "JOB_PROVIDER", job_provider)
    assert active_job_provider_id() == expected


@pytest.mark.parametrize(
    ("provider_id", "kind"),
    [("adzuna", "job"), ("demo-jobs", "job"), ("anthropic", "llm"), ("ollama", "llm"), ("demo-ai", "llm")],
)
def test_get_or_create_accepts_every_known_provider(db_session, provider_id, kind):
    row = get_or_create(db_session, provider_id, kind)
    assert row.id == provider_id
    assert row.kind == kind


def test_get_or_create_rejects_known_id_with_wrong_kind(db_session):
    with pytest.raises(ValueError):
        get_or_create(db_session, "ollama", "job")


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


def test_get_or_create_rejects_unknown_provider_id(db_session):
    with pytest.raises(ValueError):
        get_or_create(db_session, "not-a-real-provider", "job")


# The simulated race adds a second instance under an identity key the session
# already holds, which is exactly what SQLAlchemy's SAWarning describes -- the
# warning is the scenario under test, not a problem with it.
@pytest.mark.filterwarnings("ignore:New instance .* conflicts with persistent instance")
def test_get_or_create_recovers_when_a_concurrent_insert_wins_the_race(db_session, monkeypatch):
    """Simulates the race window: our own existence-check misses a row
    another (simulated-concurrent) transaction already committed, so our
    own insert attempt hits the real primary-key constraint -- get_or_create
    must recover by returning that row, not propagate a raw IntegrityError.
    Mirrors test_job_upsert.py's identical race test for _upsert_one."""
    existing = ProviderSettings(id="adzuna", kind="job", enabled=False, config={"from": "concurrent"})
    db_session.add(existing)
    db_session.commit()

    real_get = db_session.get
    call_count = {"n": 0}

    def fake_get(entity, ident, *args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return None  # simulate our transaction's snapshot missing the other transaction's commit
        return real_get(entity, ident, *args, **kwargs)

    monkeypatch.setattr(db_session, "get", fake_get)

    row = get_or_create(db_session, "adzuna", "job")

    assert row.id == "adzuna"
    assert row.enabled is False  # the concurrently-committed row, not a fresh default
    assert row.config == {"from": "concurrent"}
    assert db_session.query(ProviderSettings).count() == 1
