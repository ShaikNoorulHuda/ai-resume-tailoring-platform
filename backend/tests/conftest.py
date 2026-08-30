import os

os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ENV", "development")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base


@pytest.fixture()
def db_session():
    # StaticPool: FastAPI TestClient runs sync route handlers in a worker
    # thread (via anyio.to_thread), not the thread that created this engine.
    # Without StaticPool, SQLAlchemy's default SQLite pool hands that worker
    # thread a brand-new connection to a brand-new (empty) `:memory:`
    # database, so queries issued from inside a route fail with
    # "no such table". StaticPool keeps the whole fixture on one shared
    # connection regardless of which thread uses it.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    import app.models.user  # noqa: F401  (ensures models are registered on Base)
    import app.models.profile  # noqa: F401
    import app.models.token  # noqa: F401
    import app.models.audit  # noqa: F401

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
