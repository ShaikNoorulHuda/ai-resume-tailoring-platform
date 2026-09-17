import os

os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ENV", "development")
# Tests that don't explicitly monkeypatch AI_PROVIDER (most of them) assume
# the real AnthropicProvider path -- pin it so a developer's local
# backend/.env (e.g. AI_PROVIDER=demo or =ollama for their own dev server)
# never changes what the suite exercises.
os.environ.setdefault("AI_PROVIDER", "anthropic")
os.environ.setdefault("JOB_PROVIDER", "adzuna")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base

# Ensure all models are registered on Base before any tests run
import app.models  # noqa: F401


@pytest.fixture()
def db_session():
    # StaticPool: FastAPI TestClient runs sync route handlers in a worker
    # thread (via anyio.to_thread), not the thread that created this engine.
    # Without StaticPool, SQLAlchemy's default SQLite pool hands that worker
    # thread a brand-new connection to a brand-new (empty) `:memory:`
    # database, so queries issued from inside a route fail with
    # "no such table". StaticPool keeps the whole fixture on one shared
    # connection regardless of which thread uses it.
    #
    # The engine itself isn't exposed as a separate fixture: a test whose
    # production code needs to open its own, genuinely separate Session
    # (e.g. one it can safely .close() without detaching this session's
    # objects) can bind a fresh sessionmaker() to `db_session.bind` --
    # SQLAlchemy always exposes the engine a Session was constructed with
    # via that attribute -- and still see this fixture's committed rows
    # over the same shared connection.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    from app.core.rate_limit import limiter

    limiter.reset()
    yield
