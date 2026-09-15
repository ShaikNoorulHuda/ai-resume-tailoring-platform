"""Verifies Phase 6 Spec 2's index additions actually exist, both in the
test-only schema (Base.metadata.create_all, used by every other test's
db_session fixture) and in a real migration-driven database (alembic
upgrade/downgrade against a scratch sqlite file — create_all never runs
migrations, so the usage_events composite index this spec adds only in
the migration is otherwise never exercised by any test)."""

import contextlib
import os
import tempfile

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

import app.config


@contextlib.contextmanager
def _scratch_sqlite_url(monkeypatch):
    """A throwaway sqlite file, pointed at by settings.DATABASE_URL (which
    migrations/env.py reads) for the duration of the block. Windows keeps a
    file lock on a still-open sqlite connection, so the file is removed
    best-effort on cleanup rather than asserted to succeed -- that's a
    temp-file-harness detail, not part of what this test verifies.

    Patches the `settings` attribute on the `app.config` module object
    (fetched fresh here, not imported once at module-collection time) --
    test_config.py's test_jwt_secret_too_short_raises does
    `importlib.reload(app.config)`, which replaces `app.config.settings`
    with a brand-new Settings instance. A `from app.config import
    settings` at this file's top would bind the pre-reload object, while
    migrations/env.py's own `from app.config import settings` (executed
    fresh on every alembic command, since alembic loads env.py via
    importlib each time) picks up whichever object is current at that
    moment -- silently patching a since-replaced object and leaving
    env.py to read the real, unpatched DATABASE_URL. Only reproduces when
    test_config.py has already run first (full-suite order), not in
    isolation."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)  # alembic/sqlite creates it fresh
    url = f"sqlite:///{path}"
    monkeypatch.setattr(app.config.settings, "DATABASE_URL", url)
    try:
        yield url
    finally:
        with contextlib.suppress(PermissionError, FileNotFoundError):
            os.remove(path)

# (table, column) pairs that get a model-level index=True in this spec,
# visible to Base.metadata.create_all (what db_session uses).
SINGLE_COLUMN_INDEXES = [
    ("users", "created_at"),
    ("users", "last_login_at"),
    ("resumes", "uploaded_at"),
    ("resume_versions", "created_at"),
    ("jobs", "first_seen_at"),
    ("audit_log", "user_id"),
    ("audit_log", "action"),
    ("audit_log", "created_at"),
]


def _indexed_columns(inspector, table):
    columns = set()
    for idx in inspector.get_indexes(table):
        columns.update(idx["column_names"])
    return columns


def test_single_column_indexes_present_after_create_all(db_session):
    inspector = inspect(db_session.get_bind())
    for table, column in SINGLE_COLUMN_INDEXES:
        assert column in _indexed_columns(inspector, table), f"{table}.{column} not indexed"


def test_usage_events_provider_created_composite_index_via_migration(monkeypatch):
    """create_all can't create this one (it's migration-only, matching
    0009_usage_events.py's existing ix_usage_events_type_created
    precedent) -- run the real migration against a scratch file instead."""
    with _scratch_sqlite_url(monkeypatch) as scratch_url:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")

        engine = create_engine(scratch_url)
        try:
            inspector = inspect(engine)
            indexes = inspector.get_indexes("usage_events")
            composite = [idx for idx in indexes if idx["column_names"] == ["provider", "created_at"]]
            assert composite, f"expected a (provider, created_at) composite index, got {indexes}"
        finally:
            engine.dispose()

        command.downgrade(cfg, "-1")


def test_migration_downgrade_drops_all_new_indexes(monkeypatch):
    """Targets the perf-indexes revision by id rather than the relative
    "-1" -- head has since grown later migrations (e.g. 0012's external
    job import), so "-1" would only undo the newest one instead of the
    perf-indexes migration this test actually exercises."""
    with _scratch_sqlite_url(monkeypatch) as scratch_url:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "a7d3e5f19c02")

        engine = create_engine(scratch_url)
        try:
            inspector = inspect(engine)
            for table, column in SINGLE_COLUMN_INDEXES:
                assert column not in _indexed_columns(inspector, table), f"{table}.{column} still indexed after downgrade"
            usage_indexes = inspector.get_indexes("usage_events")
            assert not any(idx["column_names"] == ["provider", "created_at"] for idx in usage_indexes)
        finally:
            engine.dispose()
