# Phase 1 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the AI Career Intelligence Platform's foundation — auth, DB, roles, dashboard shell, career profile CRUD — as working, tested software, per `docs/superpowers/specs/2026-08-30-phase1-foundation-design.md`.

**Architecture:** FastAPI backend (SQLAlchemy + Alembic, SQLite dev / Postgres prod) issuing httpOnly-cookie JWTs, consumed only server-side by a Next.js (TypeScript, Tailwind, shadcn/ui) frontend. Browser never talks to the backend directly.

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, argon2-cffi, PyJWT, slowapi, pytest; Node 20+, Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Vitest.

## Global Constraints

- Password hashing: argon2 (argon2-cffi), not bcrypt/plain passlib.
- JWT: HS256, access token 15 min, refresh token 7 days. `JWT_SECRET` must be ≥32 chars, validated at startup.
- Refresh tokens stored only as a hash, never raw; rotated (old revoked, new issued) on every use.
- Cookies: httpOnly, secure (disabled only when `ENV=development`), samesite=lax.
- CSRF: custom header `X-Requested-With: career-intel-frontend` required on all mutating requests except register/login.
- Rate limit: 5/minute/IP on register, login, forgot-password (slowapi).
- CORS: locked to `FRONTEND_ORIGIN` env var only, `allow_credentials=True`.
- DB columns must be Postgres-portable: `JSON` not `JSONB`, no native `ARRAY`, UUIDs stored as `String(36)`.
- API response envelope: every endpoint returns `{"data": ..., "error": ...}`; errors never include stack traces.
- RBAC: exactly two roles, `USER` and `ADMIN`. Every admin route guarded server-side by a `require_role(ADMIN)` FastAPI dependency — never trust a frontend-only check.
- Ownership: profile reads/writes always filter by `current_user.id` from the verified JWT, never a client-supplied id.
- `audit_log` row written on register, login, and any future role change.
- No secrets (`JWT_SECRET`, `DATABASE_URL`, etc.) ever shipped to the frontend bundle.
- Soft-delete only: account deletion sets `is_active=false`, no hard delete in this phase.
- Sidebar/dashboard items for features not yet built (My Resume, Find Jobs, etc.) are rendered visibly but disabled with a "coming soon" tooltip — never hidden, never a dead unlabeled button.

---

## Task List Overview

Backend (Tasks 1–11) then Frontend (Tasks 12–20). Each task is independently testable; later tasks depend only on interfaces declared in earlier tasks' **Produces** blocks.

1. Backend scaffold: config, database, time util
2. DB models + Alembic migration
3. Security core (password hashing, JWT, refresh-token hashing)
4. Auth dependencies (get_current_user, require_role, require_csrf_header)
5. Register + Login endpoints
6. Refresh + Logout endpoints
7. Forgot-password + Reset-password endpoints
8. `/me` endpoint + profile completeness util
9. Profile GET/PUT endpoints (ownership-enforced)
10. Admin list-users endpoint (RBAC-enforced)
11. App wiring: CORS, security headers, rate limiting, error envelope
12. Frontend scaffold (Next.js + TS + Tailwind + shadcn/ui)
13. API client lib + shared types
14. Landing page
15. Register + Login pages
16. Auth-guard layout + middleware for `(app)` routes
17. Dashboard page
18. Career Profile page
19. Backend: change-password + deactivate-account endpoints
20. Settings page (frontend)
21. Admin shell stub + role guard

---

### Task 1: Backend scaffold — config, database, time util

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/.env.example`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/database.py`
- Create: `backend/app/core/__init__.py`
- Create: `backend/app/core/timeutil.py`
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Consumes: nothing (first task).
- Produces:
  - `app.config.settings` — a `Settings` instance with fields `DATABASE_URL: str`, `JWT_SECRET: str`, `JWT_ALGORITHM: str`, `ACCESS_TOKEN_EXPIRE_MINUTES: int`, `REFRESH_TOKEN_EXPIRE_DAYS: int`, `FRONTEND_ORIGIN: str`, `ENV: str`.
  - `app.database.Base` — SQLAlchemy `DeclarativeBase` subclass for all models.
  - `app.database.get_db()` — FastAPI dependency yielding a `Session`.
  - `app.core.timeutil.utcnow() -> datetime` — timezone-aware UTC now.
  - `backend/tests/conftest.py` fixture `db_session` — a fresh in-memory-SQLite `Session` per test.

- [ ] **Step 1: Write requirements.txt**

```text
fastapi==0.115.0
uvicorn[standard]==0.30.6
sqlalchemy==2.0.35
alembic==1.13.3
pydantic==2.9.2
pydantic-settings==2.5.2
email-validator==2.2.0
argon2-cffi==23.1.0
pyjwt==2.9.0
slowapi==0.1.9
python-dotenv==1.0.1
pytest==8.3.3
httpx==0.27.2
```

- [ ] **Step 2: Write .env.example**

```text
DATABASE_URL=sqlite:///./career_intel.db
JWT_SECRET=change-this-to-a-random-32-plus-character-secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
FRONTEND_ORIGIN=http://localhost:3000
ENV=development
```

- [ ] **Step 3: Write app/config.py**

```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./career_intel.db"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    ENV: str = "development"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

if len(settings.JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters long")
```

- [ ] **Step 4: Write app/core/timeutil.py**

```python
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
```

- [ ] **Step 5: Write app/database.py**

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

- [ ] **Step 6: Create empty package markers**

`backend/app/__init__.py` — empty file.
`backend/app/core/__init__.py` — empty file.
`backend/tests/__init__.py` — empty file.

- [ ] **Step 7: Write tests/conftest.py**

```python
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
    # StaticPool: FastAPI's TestClient runs sync route handlers in a worker
    # thread, not the thread that created this engine. Without StaticPool,
    # SQLAlchemy's default SQLite pool hands that worker thread a brand-new
    # connection to a brand-new (empty) `:memory:` database, so any query
    # issued from inside a route fails with "no such table" — this only
    # bites once a later task's test makes a real HTTP round-trip through a
    # route that queries the DB (Task 1's own test doesn't). StaticPool
    # keeps the whole fixture on one shared connection regardless of thread.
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
```

Note: the model imports in this fixture will fail until Task 2 creates those files — that's expected; Task 1's own test (Step 8) doesn't use `db_session`.

- [ ] **Step 8: Write the failing test**

```python
# backend/tests/test_config.py
from app.config import settings


def test_settings_load_from_env():
    assert settings.JWT_ALGORITHM == "HS256"
    assert settings.ACCESS_TOKEN_EXPIRE_MINUTES == 15
    assert settings.REFRESH_TOKEN_EXPIRE_DAYS == 7


def test_jwt_secret_too_short_raises(monkeypatch):
    import importlib
    monkeypatch.setenv("JWT_SECRET", "short")
    import app.config as config_module
    with pytest.raises(RuntimeError):
        importlib.reload(config_module)
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
    importlib.reload(config_module)
```

Add `import pytest` at the top of the file.

- [ ] **Step 9: Run test to verify it fails (module not found)**

Run (from `backend/`): `pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app'` (nothing written yet in the real run order; if files from steps 1–7 are already saved, this instead passes immediately — in that case skip to Step 11).

- [ ] **Step 10: Install dependencies and re-run**

Run: `pip install -r requirements.txt` (from `backend/`)
Then: `pytest tests/test_config.py -v`
Expected: PASS (2 passed)

- [ ] **Step 11: Commit**

```bash
git add backend/requirements.txt backend/.env.example backend/app/__init__.py backend/app/config.py backend/app/database.py backend/app/core/__init__.py backend/app/core/timeutil.py backend/tests/__init__.py backend/tests/conftest.py backend/tests/test_config.py
git commit -m "feat(backend): config, database session, time util"
```

---

### Task 2: DB models + Alembic migration

**Files:**
- Create: `backend/app/models/__init__.py`
- Create: `backend/app/models/user.py`
- Create: `backend/app/models/profile.py`
- Create: `backend/app/models/token.py`
- Create: `backend/app/models/audit.py`
- Create: `backend/alembic.ini`
- Create: `backend/migrations/env.py`
- Create: `backend/migrations/script.py.mako`
- Create: `backend/migrations/versions/0001_initial.py`
- Test: `backend/tests/test_models.py`

**Interfaces:**
- Consumes: `app.database.Base`, `app.core.timeutil.utcnow` (Task 1).
- Produces:
  - `app.models.user.User` — columns `id, email, password_hash, full_name, role, is_active, created_at, updated_at, last_login_at`; relationship `profile`.
  - `app.models.user.UserRole` — `str` enum, members `USER`, `ADMIN`.
  - `app.models.profile.UserProfile` — columns `id, user_id, phone, location, current_role, target_roles, years_experience, industries, skills, preferred_countries, preferred_cities, remote_preference, salary_min, salary_max, salary_currency, job_types, work_authorization, updated_at`.
  - `app.models.token.RefreshToken` — columns `id, user_id, token_hash, expires_at, revoked_at, created_at`.
  - `app.models.token.PasswordResetToken` — columns `id, user_id, token_hash, expires_at, used_at, created_at`.
  - `app.models.audit.AuditLog` — columns `id, user_id, action, target_type, target_id, meta, created_at`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_models.py
import uuid

from app.models.user import User, UserRole
from app.models.profile import UserProfile


def test_create_user_and_profile(db_session):
    user = User(
        id=str(uuid.uuid4()),
        email="jane@example.com",
        password_hash="hashed",
        full_name="Jane Doe",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    profile = UserProfile(user_id=user.id, skills={"programming": ["Python"]})
    db_session.add(profile)
    db_session.commit()

    fetched = db_session.get(User, user.id)
    assert fetched.email == "jane@example.com"
    assert fetched.role == UserRole.USER
    assert fetched.is_active is True
    assert fetched.profile.skills == {"programming": ["Python"]}
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models'`

- [ ] **Step 3: Write app/models/__init__.py**

Empty file.

- [ ] **Step 4: Write app/models/user.py**

```python
import enum
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.database import Base

if TYPE_CHECKING:
    from app.models.profile import UserProfile


class UserRole(str, enum.Enum):
    USER = "USER"
    ADMIN = "ADMIN"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.USER, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped["datetime"] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped["datetime"] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    last_login_at: Mapped["datetime | None"] = mapped_column(DateTime, nullable=True)

    profile: Mapped["UserProfile"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
```

Add `from datetime import datetime` to the imports (used only for the type hints above) — put it at the top with the other imports: `from datetime import datetime`.

- [ ] **Step 5: Write app/models/profile.py**

```python
from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.database import Base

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
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user: Mapped["User"] = relationship(back_populates="profile")
```

- [ ] **Step 6: Write app/models/token.py**

```python
from datetime import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database import Base


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

- [ ] **Step 7: Write app/models/audit.py**

```python
from datetime import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

- [ ] **Step 8: Populate app/models/__init__.py**

Overwrite the empty file from Step 3 — now that all four model modules exist:

```python
# Importing every model module here — rather than leaving this file empty
# and relying on whichever submodule happens to be imported first — is what
# makes SQLAlchemy's forward-ref relationships (e.g. UserProfile's
# `Mapped["User"]`, User's `Mapped["UserProfile"]`) resolve correctly
# regardless of import order. Python always runs a package's __init__.py
# before any of its submodules, so `import app.models.profile` alone is
# enough to also register `User` (and vice versa) before ORM mapper
# configuration ever runs.
from app.models.audit import AuditLog
from app.models.profile import UserProfile
from app.models.token import PasswordResetToken, RefreshToken
from app.models.user import User, UserRole

__all__ = [
    "AuditLog",
    "PasswordResetToken",
    "RefreshToken",
    "User",
    "UserProfile",
    "UserRole",
]
```

Without this, `Mapped["User"]`/`Mapped["UserProfile"]` forward-refs only resolve when both modules happen to already be imported somewhere else in the process — true by accident when running the full test suite, but false (and a hard `InvalidRequestError`) when running a single test file that only imports one of the two directly. This was caught in practice during Task 8; fixed here so it never surfaces later.

- [ ] **Step 9: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_models.py -v`
Expected: PASS (1 passed)

- [ ] **Step 10: Initialize Alembic and write the initial migration**

Run (from `backend/`): `alembic init migrations`

Replace the generated `backend/alembic.ini`'s `sqlalchemy.url` line with:

```ini
sqlalchemy.url =
```

(left blank — `migrations/env.py` sets it from `app.config.settings` at runtime instead, so the same file works for SQLite dev and Postgres prod.)

Replace `backend/migrations/env.py` with:

```python
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import settings
from app.database import Base
import app.models.user  # noqa: F401
import app.models.profile  # noqa: F401
import app.models.token  # noqa: F401
import app.models.audit  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

Run: `alembic revision --autogenerate -m "initial schema"`
Expected: creates `backend/migrations/versions/<hash>_initial_schema.py` containing `create_table` calls for `users`, `user_profiles`, `refresh_tokens`, `password_reset_tokens`, `audit_log`.

Rename that generated file to `backend/migrations/versions/0001_initial.py` (for a stable, readable filename).

- [ ] **Step 11: Apply the migration and verify**

Run: `alembic upgrade head`
Expected: no errors; `career_intel.db` now contains the five tables.

Run: `sqlite3 career_intel.db ".tables"` (or open the file with any SQLite browser)
Expected: `users`, `user_profiles`, `refresh_tokens`, `password_reset_tokens`, `audit_log`, `alembic_version`

- [ ] **Step 12: Commit**

```bash
git add backend/app/models backend/alembic.ini backend/migrations backend/tests/test_models.py
git commit -m "feat(backend): DB models and initial Alembic migration"
```

---

### Task 3: Security core — password hashing, JWT, refresh-token hashing

**Files:**
- Create: `backend/app/core/security.py`
- Test: `backend/tests/test_security.py`

**Interfaces:**
- Consumes: `app.config.settings` (Task 1).
- Produces:
  - `hash_password(password: str) -> str`
  - `verify_password(password: str, password_hash: str) -> bool`
  - `create_access_token(user_id: str) -> str`
  - `decode_access_token(token: str) -> dict` — raises `jwt.PyJWTError` on invalid/expired.
  - `create_refresh_token() -> tuple[str, str, datetime]` — `(raw_token, token_hash, expires_at)`.
  - `verify_refresh_token(raw: str, token_hash: str) -> bool`

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_security.py
import time

import jwt
import pytest

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    verify_password,
    verify_refresh_token,
)


def test_password_hash_and_verify_roundtrip():
    hashed = hash_password("correct-horse-battery-staple")
    assert hashed != "correct-horse-battery-staple"
    assert verify_password("correct-horse-battery-staple", hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_access_token_roundtrip():
    token = create_access_token("user-123")
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["type"] == "access"


def test_access_token_rejects_tampering():
    token = create_access_token("user-123")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token + "tampered")


def test_refresh_token_hash_roundtrip():
    raw, token_hash, expires_at = create_refresh_token()
    assert raw != token_hash
    assert verify_refresh_token(raw, token_hash) is True
    assert verify_refresh_token("wrong-token", token_hash) is False
    assert expires_at > __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_security.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.security'`

- [ ] **Step 3: Write app/core/security.py**

```python
import uuid
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import settings
from app.core.timeutil import utcnow

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: str) -> str:
    now = utcnow()
    payload = {
        "sub": user_id,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])


def create_refresh_token() -> tuple[str, str, datetime]:
    """Raw refresh tokens are opaque random strings (not JWTs) so a stolen
    DB row (the hash) can't be used to mint a valid token, and lookup is by
    hash comparison rather than a fast-but-forgeable equality check."""
    raw = str(uuid.uuid4()) + str(uuid.uuid4())
    token_hash = _hasher.hash(raw)
    expires_at = utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    return raw, token_hash, expires_at


def verify_refresh_token(raw: str, token_hash: str) -> bool:
    try:
        return _hasher.verify(token_hash, raw)
    except VerifyMismatchError:
        return False
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_security.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/security.py backend/tests/test_security.py
git commit -m "feat(backend): password hashing, JWT, refresh-token core"
```

---

### Task 4: Auth dependencies — get_current_user, require_role, require_csrf_header

**Files:**
- Create: `backend/app/core/deps.py`
- Test: `backend/tests/test_deps.py`

**Interfaces:**
- Consumes: `app.database.get_db` (Task 1), `app.models.user.User, UserRole` (Task 2), `app.core.security.decode_access_token` (Task 3).
- Produces:
  - `get_current_user(request: Request, db: Session = Depends(get_db)) -> User` — FastAPI dependency; raises `HTTPException(401)` if no/invalid/expired cookie or inactive user.
  - `require_role(role: UserRole)` — returns a dependency callable that raises `HTTPException(403)` if `current_user.role != role`.
  - `require_csrf_header(request: Request) -> None` — raises `HTTPException(403)` unless header `X-Requested-With: career-intel-frontend` is present.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_deps.py
import uuid

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from app.core.deps import get_current_user, require_csrf_header, require_role
from app.core.security import create_access_token
from app.database import get_db
from app.models.user import User, UserRole


@pytest.fixture()
def app_client(db_session):
    user = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    admin = User(id=str(uuid.uuid4()), email="admin@example.com", password_hash="x", full_name="Admin", role=UserRole.ADMIN)
    db_session.add_all([user, admin])
    db_session.commit()

    app = FastAPI()

    @app.get("/whoami")
    def whoami(current=Depends(get_current_user)):
        return {"id": current.id}

    @app.get("/admin-only")
    def admin_only(current=Depends(require_role(UserRole.ADMIN))):
        return {"id": current.id}

    @app.post("/mutate", dependencies=[Depends(require_csrf_header)])
    def mutate():
        return {"ok": True}

    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user, admin


def test_get_current_user_requires_cookie(app_client):
    client, user, admin = app_client
    resp = client.get("/whoami")
    assert resp.status_code == 401


def test_get_current_user_with_valid_cookie(app_client):
    client, user, admin = app_client
    token = create_access_token(user.id)
    client.cookies.set("access_token", token)
    resp = client.get("/whoami")
    assert resp.status_code == 200
    assert resp.json()["id"] == user.id


def test_require_role_blocks_wrong_role(app_client):
    client, user, admin = app_client
    token = create_access_token(user.id)
    client.cookies.set("access_token", token)
    resp = client.get("/admin-only")
    assert resp.status_code == 403


def test_require_role_allows_correct_role(app_client):
    client, user, admin = app_client
    token = create_access_token(admin.id)
    client.cookies.set("access_token", token)
    resp = client.get("/admin-only")
    assert resp.status_code == 200


def test_csrf_header_required(app_client):
    client, user, admin = app_client
    resp = client.post("/mutate")
    assert resp.status_code == 403
    resp = client.post("/mutate", headers={"X-Requested-With": "career-intel-frontend"})
    assert resp.status_code == 200
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_deps.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.deps'`

- [ ] **Step 3: Write app/core/deps.py**

```python
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User, UserRole

CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "career-intel-frontend"


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.get(User, payload["sub"])
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


def require_role(role: UserRole):
    def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role != role:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return checker


def require_csrf_header(request: Request) -> None:
    if request.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing CSRF header")
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_deps.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/deps.py backend/tests/test_deps.py
git commit -m "feat(backend): auth dependencies (current user, RBAC, CSRF)"
```

---

### Task 5: Register + Login endpoints

**Files:**
- Create: `backend/app/schemas/__init__.py`
- Create: `backend/app/schemas/auth.py`
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/api/auth.py`
- Create: `backend/app/core/rate_limit.py`
- Test: `backend/tests/test_auth_register_login.py`

**Interfaces:**
- Consumes: `app.database.get_db` (1), `app.models.user.User, UserRole` (2), `app.models.token.RefreshToken` (2), `app.models.audit.AuditLog` (2), `app.core.security.hash_password, verify_password, create_access_token, create_refresh_token` (3).
- Produces:
  - `app.schemas.auth.RegisterRequest, LoginRequest` — Pydantic models.
  - `app.api.auth.router` — FastAPI `APIRouter` with (so far) `POST /register`, `POST /login`. Later tasks (6–8) add more routes to this same router.
  - `app.api.auth.ACCESS_COOKIE = "access_token"`, `app.api.auth.REFRESH_COOKIE = "refresh_token"`, `app.api.auth._set_auth_cookies(response, access_token, refresh_token)`, `app.api.auth._clear_auth_cookies(response)` — used by Tasks 6–7.
  - `app.core.rate_limit.limiter` — a `slowapi.Limiter` instance, applied via `@limiter.limit(...)` decorators; wired into the app in Task 11.
  - `_reset_rate_limiter` autouse fixture in `backend/tests/conftest.py` — resets `limiter`'s shared in-memory counters before every test in the suite, so later test files (6, 7, 19, 11) that also call rate-limited endpoints don't trip spurious 429s from this task's tests.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_auth_register_login.py
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def test_register_creates_user_and_sets_cookies(client):
    resp = client.post(
        "/api/auth/register",
        json={"email": "new@example.com", "password": "supersecret123", "full_name": "New User"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["data"]["email"] == "new@example.com"
    assert body["data"]["role"] == "USER"
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies


def test_register_duplicate_email_rejected(client):
    client.post("/api/auth/register", json={"email": "dup@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/register", json={"email": "dup@example.com", "password": "supersecret123", "full_name": "B"})
    assert resp.status_code == 409


def test_register_weak_password_rejected(client):
    resp = client.post("/api/auth/register", json={"email": "weak@example.com", "password": "short", "full_name": "A"})
    assert resp.status_code == 422


def test_login_with_correct_credentials(client):
    client.post("/api/auth/register", json={"email": "login@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/login", json={"email": "login@example.com", "password": "supersecret123"})
    assert resp.status_code == 200
    assert "access_token" in resp.cookies


def test_login_with_wrong_password_rejected(client):
    client.post("/api/auth/register", json={"email": "login2@example.com", "password": "supersecret123", "full_name": "A"})
    resp = client.post("/api/auth/login", json={"email": "login2@example.com", "password": "wrongpassword"})
    assert resp.status_code == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_auth_register_login.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api'`

- [ ] **Step 3: Write app/schemas/__init__.py**

Empty file.

- [ ] **Step 4: Write app/schemas/auth.py**

```python
from pydantic import BaseModel, EmailStr, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v

    @field_validator("full_name")
    @classmethod
    def full_name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Full name is required")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v
```

- [ ] **Step 5: Write app/core/rate_limit.py**

```python
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
```

`limiter` is a module-level singleton — every test in the whole `pytest`
run shares its in-memory counters, regardless of which isolated
`FastAPI()` app a given test builds. Left alone, register/login calls
made by *other* test files would count toward the same 5/minute bucket
and cause unrelated tests to fail with spurious 429s. Step 6 below fixes
this by resetting it before every test.

- [ ] **Step 6: Reset the rate limiter between tests**

Append to `backend/tests/conftest.py` (after the existing `db_session`
fixture):

```python
@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    from app.core.rate_limit import limiter

    limiter.reset()
    yield
```

`autouse=True` means this runs for every test automatically — including
ones outside this task — so no other test file needs to know the limiter
exists.

- [ ] **Step 7: Write app/api/__init__.py**

Empty file.

- [ ] **Step 8: Write app/api/auth.py**

```python
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import require_csrf_header
from app.core.rate_limit import limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.audit import AuditLog
from app.models.token import RefreshToken
from app.models.user import User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest

router = APIRouter()

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    secure = settings.ENV != "development"
    response.set_cookie(
        ACCESS_COOKIE, access_token, httponly=True, secure=secure, samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE, refresh_token, httponly=True, secure=secure, samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400, path="/api/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


def _user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role.value}


@router.post("/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def register(request: Request, payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        id=str(uuid.uuid4()),
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.USER,
    )
    db.add(user)
    db.flush()

    raw_refresh, refresh_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=refresh_hash, expires_at=expires_at))
    db.add(AuditLog(user_id=user.id, action="register", target_type="user", target_id=user.id))
    db.commit()

    access_token = create_access_token(user.id)
    _set_auth_cookies(response, access_token, raw_refresh)
    return {"data": _user_out(user), "error": None}


@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    raw_refresh, refresh_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=refresh_hash, expires_at=expires_at))
    user.last_login_at = utcnow()
    db.add(AuditLog(user_id=user.id, action="login", target_type="user", target_id=user.id))
    db.commit()

    access_token = create_access_token(user.id)
    _set_auth_cookies(response, access_token, raw_refresh)
    return {"data": _user_out(user), "error": None}
```

Note: `register` and `login` both `raise HTTPException(...)` on their error paths rather than building the `{"data", "error"}` envelope by hand. That envelope only actually exists once Task 11's global exception handler wraps `HTTPException` — until then, an isolated test app (like this task's own) that hits one of these branches gets Starlette's bare `{"detail": ...}` body instead. This is deliberate and consistent with every later task's tests (6, 7, 9, 10, 19 all raise `HTTPException` freely and only assert `status_code` on error paths, never `resp.json()["data"]`) — don't special-case one route's error handling to satisfy a test's envelope assertion; if a test needs to check an error body's shape, do it against the fully-wired app in or after Task 11, not an isolated per-task test app.

Note: `@limiter.limit(...)` enforces against the `limiter` singleton itself, not through `app.state` — so it works the same whether the router is mounted on this task's throwaway `FastAPI()` test app or on the real app in Task 11. `app.state.limiter` (wired in Task 11) is only needed for slowapi's exception handler to format the 429 response; Task 11 adds a dedicated rate-limit test against the fully wired app. The `_reset_rate_limiter` autouse fixture from Step 6 is what keeps this shared singleton from leaking state between tests.

- [ ] **Step 9: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_auth_register_login.py -v`
Expected: PASS (5 passed)

- [ ] **Step 10: Commit**

```bash
git add backend/app/schemas backend/app/api/__init__.py backend/app/api/auth.py backend/app/core/rate_limit.py backend/tests/conftest.py backend/tests/test_auth_register_login.py
git commit -m "feat(backend): register + login endpoints"
```

---

### Task 6: Refresh + Logout endpoints

**Files:**
- Modify: `backend/app/api/auth.py` (append two routes)
- Test: `backend/tests/test_auth_refresh_logout.py`

**Interfaces:**
- Consumes: `app.api.auth.router, ACCESS_COOKIE, REFRESH_COOKIE, _set_auth_cookies, _clear_auth_cookies` (Task 5), `app.core.security.verify_refresh_token, create_refresh_token, create_access_token` (Task 3), `app.core.deps.require_csrf_header` (Task 4).
- Produces: `POST /refresh`, `POST /logout` added to `app.api.auth.router`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_auth_refresh_logout.py
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def _register(client, email="refresh@example.com"):
    return client.post("/api/auth/register", json={"email": email, "password": "supersecret123", "full_name": "A"})


def test_refresh_rotates_token_and_old_one_stops_working(client):
    _register(client)
    old_refresh_cookie = client.cookies.get("refresh_token")

    resp = client.post("/api/auth/refresh", headers=CSRF)
    assert resp.status_code == 200
    new_refresh_cookie = client.cookies.get("refresh_token")
    assert new_refresh_cookie != old_refresh_cookie

    client.cookies.set("refresh_token", old_refresh_cookie)
    resp2 = client.post("/api/auth/refresh", headers=CSRF)
    assert resp2.status_code == 401


def test_refresh_without_csrf_header_rejected(client):
    _register(client)
    resp = client.post("/api/auth/refresh")
    assert resp.status_code == 403


def test_refresh_without_cookie_rejected(client):
    resp = client.post("/api/auth/refresh", headers=CSRF)
    assert resp.status_code == 401


def test_logout_clears_cookies_and_revokes_refresh_token(client):
    _register(client, "logout@example.com")
    resp = client.post("/api/auth/logout", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["logged_out"] is True

    resp2 = client.post("/api/auth/refresh", headers=CSRF)
    assert resp2.status_code == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_auth_refresh_logout.py -v`
Expected: FAIL — `404 Not Found` for `/api/auth/refresh` (route doesn't exist yet).

- [ ] **Step 3: Append to app/api/auth.py**

Add these imports to the existing import block at the top of the file:

```python
from app.core.security import verify_refresh_token
```

Append these two routes at the end of the file:

```python
@router.post("/refresh", dependencies=[Depends(require_csrf_header)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")

    now = utcnow()
    candidates = db.scalars(
        select(RefreshToken).where(RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now)
    ).all()
    matched = next((t for t in candidates if verify_refresh_token(raw, t.token_hash)), None)
    if matched is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    matched.revoked_at = now
    new_raw, new_hash, new_expires = create_refresh_token()
    db.add(RefreshToken(user_id=matched.user_id, token_hash=new_hash, expires_at=new_expires))
    db.commit()

    access_token = create_access_token(matched.user_id)
    _set_auth_cookies(response, access_token, new_raw)
    return {"data": {"refreshed": True}, "error": None}


@router.post("/logout", dependencies=[Depends(require_csrf_header)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        candidates = db.scalars(select(RefreshToken).where(RefreshToken.revoked_at.is_(None))).all()
        matched = next((t for t in candidates if verify_refresh_token(raw, t.token_hash)), None)
        if matched:
            matched.revoked_at = utcnow()
            db.commit()
    _clear_auth_cookies(response)
    return {"data": {"logged_out": True}, "error": None}
```

Known tradeoff, accepted for Phase 1: refresh/logout scan all non-revoked tokens and verify each by hash, an O(n) lookup over active sessions. Fine at low user counts; if it becomes a bottleneck, a later phase can add a fast non-secret lookup key alongside the hash.

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_auth_refresh_logout.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/auth.py backend/tests/test_auth_refresh_logout.py
git commit -m "feat(backend): refresh + logout endpoints"
```

---

### Task 7: Forgot-password + Reset-password endpoints

**Files:**
- Modify: `backend/app/api/auth.py` (append two routes)
- Test: `backend/tests/test_auth_password_reset.py`

**Interfaces:**
- Consumes: `app.api.auth.router` (5), `app.models.token.PasswordResetToken` (2), `app.core.security.hash_password, verify_password` (3, reused for token hashing).
- Produces: `POST /forgot-password`, `POST /reset-password` added to `app.api.auth.router`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_auth_password_reset.py
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def test_forgot_password_unknown_email_does_not_leak(client):
    resp = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert resp.status_code == 200
    assert "dev_reset_token" not in resp.json()["data"]


def test_forgot_and_reset_password_flow(client):
    client.post("/api/auth/register", json={"email": "reset@example.com", "password": "oldpassword1", "full_name": "A"})

    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "reset@example.com"})
    assert forgot_resp.status_code == 200
    token = forgot_resp.json()["data"]["dev_reset_token"]
    assert token

    reset_resp = client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})
    assert reset_resp.status_code == 200
    assert reset_resp.json()["data"]["reset"] is True

    login_old = client.post("/api/auth/login", json={"email": "reset@example.com", "password": "oldpassword1"})
    assert login_old.status_code == 401

    login_new = client.post("/api/auth/login", json={"email": "reset@example.com", "password": "newpassword1"})
    assert login_new.status_code == 200


def test_reset_password_rejects_invalid_token(client):
    resp = client.post("/api/auth/reset-password", json={"token": "not-a-real-token", "new_password": "newpassword1"})
    assert resp.status_code == 400


def test_reset_password_token_is_single_use(client):
    client.post("/api/auth/register", json={"email": "reuse@example.com", "password": "oldpassword1", "full_name": "A"})
    forgot_resp = client.post("/api/auth/forgot-password", json={"email": "reuse@example.com"})
    token = forgot_resp.json()["data"]["dev_reset_token"]

    first = client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})
    assert first.status_code == 200

    second = client.post("/api/auth/reset-password", json={"token": token, "new_password": "anotherpass1"})
    assert second.status_code == 400
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_auth_password_reset.py -v`
Expected: FAIL — `404 Not Found` for `/api/auth/forgot-password`.

- [ ] **Step 3: Append to app/api/auth.py**

Add these imports to the existing import block:

```python
from datetime import timedelta

from app.models.token import PasswordResetToken
from app.schemas.auth import ForgotPasswordRequest, ResetPasswordRequest
```

Append these two routes at the end of the file:

```python
@router.post("/forgot-password")
@limiter.limit("5/minute")
def forgot_password(request: Request, payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        # Same response shape whether or not the email exists, so this
        # endpoint can't be used to enumerate registered accounts.
        return {"data": {"message": "If that email exists, a reset link was generated."}, "error": None}

    raw = str(uuid.uuid4())
    token_hash = hash_password(raw)
    expires_at = utcnow() + timedelta(hours=1)
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    db.commit()

    # Dev-mode stand-in: no email provider is wired yet (see design spec
    # section 4). Returning the raw token directly keeps the reset flow
    # testable end-to-end; swapping in real email delivery later only
    # changes this one branch, not the token/endpoint contract.
    return {
        "data": {"message": "If that email exists, a reset link was generated.", "dev_reset_token": raw},
        "error": None,
    }


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    now = utcnow()
    candidates = db.scalars(
        select(PasswordResetToken).where(PasswordResetToken.used_at.is_(None), PasswordResetToken.expires_at > now)
    ).all()
    matched = next((t for t in candidates if verify_password(payload.token, t.token_hash)), None)
    if matched is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    user = db.get(User, matched.user_id)
    user.password_hash = hash_password(payload.new_password)
    matched.used_at = now
    db.commit()
    return {"data": {"reset": True}, "error": None}
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_auth_password_reset.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/auth.py backend/tests/test_auth_password_reset.py
git commit -m "feat(backend): forgot-password + reset-password endpoints"
```

---

### Task 8: `/me` endpoint + profile completeness util

**Files:**
- Create: `backend/app/core/profile_utils.py`
- Modify: `backend/app/api/auth.py` (append one route)
- Test: `backend/tests/test_profile_utils.py`
- Test: `backend/tests/test_auth_me.py`

**Interfaces:**
- Consumes: `app.models.profile.UserProfile` (2), `app.core.deps.get_current_user` (4).
- Produces: `app.core.profile_utils.compute_completeness(profile: UserProfile | None) -> int` (0–100). `GET /me` added to `app.api.auth.router`, returning `{"data": {"id", "email", "full_name", "role", "profile_completeness"}, "error": None}`.

- [ ] **Step 1: Write the failing test for the util**

```python
# backend/tests/test_profile_utils.py
from app.core.profile_utils import compute_completeness
from app.models.profile import UserProfile


def test_completeness_zero_for_no_profile():
    assert compute_completeness(None) == 0


def test_completeness_partial():
    profile = UserProfile(user_id="u1", phone="+44...", location="London")
    score = compute_completeness(profile)
    assert 0 < score < 100


def test_completeness_full():
    profile = UserProfile(
        user_id="u1",
        phone="+44...",
        location="London",
        current_role="Data Scientist",
        years_experience=5,
        skills={"programming": ["Python"]},
        target_roles=["AI Engineer"],
        industries=["Tech"],
        preferred_countries=["UK"],
        preferred_cities=["London"],
        remote_preference="remote",
        salary_min=50000,
        job_types=["full_time"],
    )
    assert compute_completeness(profile) == 100
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_profile_utils.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.profile_utils'`

- [ ] **Step 3: Write app/core/profile_utils.py**

```python
from app.models.profile import UserProfile

_COMPLETENESS_FIELDS = [
    "phone",
    "location",
    "current_role",
    "years_experience",
    "skills",
    "target_roles",
    "industries",
    "preferred_countries",
    "preferred_cities",
    "remote_preference",
    "salary_min",
    "job_types",
]


def compute_completeness(profile: UserProfile | None) -> int:
    if profile is None:
        return 0
    filled = 0
    for field in _COMPLETENESS_FIELDS:
        value = getattr(profile, field, None)
        if value not in (None, "", [], {}):
            filled += 1
    return round(filled / len(_COMPLETENESS_FIELDS) * 100)
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_profile_utils.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Write the failing test for `/me`**

```python
# backend/tests/test_auth_me.py
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def test_me_requires_auth(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_user_with_completeness(client):
    client.post("/api/auth/register", json={"email": "me@example.com", "password": "supersecret123", "full_name": "Me"})
    resp = client.get("/api/auth/me")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["email"] == "me@example.com"
    assert body["profile_completeness"] == 0
```

- [ ] **Step 6: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_auth_me.py -v`
Expected: FAIL — `404 Not Found` for `/api/auth/me`.

- [ ] **Step 7: Append to app/api/auth.py**

Add these imports to the existing import block:

```python
from app.core.deps import get_current_user
from app.core.profile_utils import compute_completeness
```

Append this route at the end of the file:

```python
@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    data = _user_out(current_user)
    data["profile_completeness"] = compute_completeness(current_user.profile)
    return {"data": data, "error": None}
```

- [ ] **Step 8: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_auth_me.py -v`
Expected: PASS (2 passed)

- [ ] **Step 9: Commit**

```bash
git add backend/app/core/profile_utils.py backend/app/api/auth.py backend/tests/test_profile_utils.py backend/tests/test_auth_me.py
git commit -m "feat(backend): /me endpoint + profile completeness util"
```

---

### Task 9: Profile GET/PUT endpoints (ownership-enforced)

**Files:**
- Create: `backend/app/schemas/profile.py`
- Create: `backend/app/api/profile.py`
- Test: `backend/tests/test_profile_api.py`

**Interfaces:**
- Consumes: `app.core.deps.get_current_user, require_csrf_header` (4), `app.core.profile_utils.compute_completeness` (8), `app.models.profile.UserProfile` (2).
- Produces: `app.api.profile.router` — `GET /`, `PUT /` (mounted at `/api/profile` in Task 11). `app.schemas.profile.ProfileUpdate`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_profile_api.py
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.profile import router as profile_router
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash=hash_password("x"), full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash=hash_password("x"), full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    app = FastAPI()
    app.include_router(profile_router, prefix="/api/profile")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user_a, user_b


def test_get_profile_requires_auth(client_and_users):
    client, user_a, user_b = client_and_users
    resp = client.get("/api/profile")
    assert resp.status_code == 401


def test_get_profile_empty_for_new_user(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["data"]["completeness"] == 0


def test_put_profile_creates_and_updates(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put(
        "/api/profile",
        json={"location": "London", "current_role": "Data Scientist", "skills": {"programming": ["Python"]}},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["location"] == "London"
    assert body["completeness"] > 0


def test_put_profile_requires_csrf_header(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put("/api/profile", json={"location": "London"})
    assert resp.status_code == 403


def test_user_cannot_read_another_users_profile(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    client.put("/api/profile", json={"location": "London"}, headers=CSRF)

    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["data"]["location"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_profile_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.profile'`

- [ ] **Step 3: Write app/schemas/profile.py**

```python
from pydantic import BaseModel


class ProfileUpdate(BaseModel):
    phone: str | None = None
    location: str | None = None
    current_role: str | None = None
    target_roles: list[str] | None = None
    years_experience: int | None = None
    industries: list[str] | None = None
    skills: dict | None = None
    preferred_countries: list[str] | None = None
    preferred_cities: list[str] | None = None
    remote_preference: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    job_types: list[str] | None = None
    work_authorization: str | None = None
```

- [ ] **Step 4: Write app/api/profile.py**

```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.profile_utils import compute_completeness
from app.database import get_db
from app.models.profile import UserProfile
from app.models.user import User
from app.schemas.profile import ProfileUpdate

router = APIRouter()

_EMPTY_PROFILE = {
    "phone": None, "location": None, "current_role": None, "target_roles": [],
    "years_experience": None, "industries": [], "skills": {}, "preferred_countries": [],
    "preferred_cities": [], "remote_preference": None, "salary_min": None, "salary_max": None,
    "salary_currency": None, "job_types": [], "work_authorization": None,
}


def _serialize(profile: UserProfile | None) -> dict:
    if profile is None:
        return dict(_EMPTY_PROFILE)
    return {
        "phone": profile.phone,
        "location": profile.location,
        "current_role": profile.current_role,
        "target_roles": profile.target_roles or [],
        "years_experience": profile.years_experience,
        "industries": profile.industries or [],
        "skills": profile.skills or {},
        "preferred_countries": profile.preferred_countries or [],
        "preferred_cities": profile.preferred_cities or [],
        "remote_preference": profile.remote_preference,
        "salary_min": profile.salary_min,
        "salary_max": profile.salary_max,
        "salary_currency": profile.salary_currency,
        "job_types": profile.job_types or [],
        "work_authorization": profile.work_authorization,
    }


@router.get("")
def get_profile(current_user: User = Depends(get_current_user)):
    data = _serialize(current_user.profile)
    data["completeness"] = compute_completeness(current_user.profile)
    return {"data": data, "error": None}


@router.put("", dependencies=[Depends(require_csrf_header)])
def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = current_user.profile
    if profile is None:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    db.commit()
    db.refresh(profile)

    data = _serialize(profile)
    data["completeness"] = compute_completeness(profile)
    return {"data": data, "error": None}
```

Ownership is enforced implicitly and unavoidably here: both routes read/write `current_user.profile` — the profile attached to the JWT-verified user from `get_current_user` — never a profile looked up by a client-supplied id. There is no code path by which one user's request can touch another's row.

- [ ] **Step 5: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_profile_api.py -v`
Expected: PASS (5 passed)

- [ ] **Step 6: Commit**

```bash
git add backend/app/schemas/profile.py backend/app/api/profile.py backend/tests/test_profile_api.py
git commit -m "feat(backend): career profile GET/PUT endpoints"
```

---

### Task 10: Admin list-users endpoint (RBAC-enforced)

**Files:**
- Create: `backend/app/api/admin.py`
- Test: `backend/tests/test_admin_api.py`

**Interfaces:**
- Consumes: `app.core.deps.require_role` (4), `app.models.user.User, UserRole` (2).
- Produces: `app.api.admin.router` — `GET /users` (mounted at `/api/admin` in Task 11).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_admin_api.py
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin import router as admin_router
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.models.user import User, UserRole


@pytest.fixture()
def client_and_users(db_session):
    regular = User(id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U", role=UserRole.USER)
    admin = User(id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm", role=UserRole.ADMIN)
    db_session.add_all([regular, admin])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_router, prefix="/api/admin")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin


def test_regular_user_forbidden(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 403


def test_unauthenticated_rejected(client_and_users):
    client, regular, admin = client_and_users
    resp = client.get("/api/admin/users")
    assert resp.status_code in (401, 403)


def test_admin_can_list_users(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com", "admin@example.com"}


def test_admin_can_search_users_by_email(client_and_users):
    client, regular, admin = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"q": "user@"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com"}
```

Note on `test_unauthenticated_rejected`: with no cookie, `get_current_user` (inside `require_role`) raises 401 before the role check ever runs — either 401 or 403 is a correct reject, hence the tuple check.

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_admin_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.admin'`

- [ ] **Step 3: Write app/api/admin.py**

```python
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.database import get_db
from app.models.user import User, UserRole

router = APIRouter()


@router.get("/users", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_users(q: str | None = Query(default=None), db: Session = Depends(get_db)):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%"))
    users = db.scalars(stmt.order_by(User.created_at.desc())).all()
    return {
        "data": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role.value,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat(),
                "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            }
            for u in users
        ],
        "error": None,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_admin_api.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/admin.py backend/tests/test_admin_api.py
git commit -m "feat(backend): admin list-users endpoint"
```

---

### Task 11: App wiring — CORS, security headers, rate limiting, error envelope

**Files:**
- Create: `backend/app/main.py`
- Test: `backend/tests/test_app_wiring.py`

**Interfaces:**
- Consumes: `app.api.auth.router` (5–8), `app.api.profile.router` (9), `app.api.admin.router` (10), `app.core.rate_limit.limiter` (5), `app.config.settings` (1).
- Produces: `app.main.app` — the fully wired FastAPI application, importable by `uvicorn app.main:app` and by the frontend's integration expectations (routes at `/api/auth/*`, `/api/profile`, `/api/admin/*`).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_app_wiring.py
import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine, get_db


@pytest.fixture()
def real_app_client(monkeypatch, tmp_path):
    # Point the real app at a throwaway SQLite file so this test doesn't
    # touch career_intel.db, then rebuild engine/session against it.
    import app.database as database_module
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    test_db_path = tmp_path / "wiring_test.db"
    test_engine = create_engine(f"sqlite:///{test_db_path}", connect_args={"check_same_thread": False})
    TestSession = sessionmaker(bind=test_engine)

    import app.models.user  # noqa: F401
    import app.models.profile  # noqa: F401
    import app.models.token  # noqa: F401
    import app.models.audit  # noqa: F401

    Base.metadata.create_all(test_engine)

    from app.main import app as fastapi_app

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    client = TestClient(fastapi_app)
    yield client
    fastapi_app.dependency_overrides.clear()


def test_cors_headers_present(real_app_client):
    resp = real_app_client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_security_headers_present(real_app_client):
    resp = real_app_client.get("/api/auth/me")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"


def test_unhandled_error_returns_envelope_without_traceback(real_app_client):
    resp = real_app_client.post("/api/auth/register", json={"email": "not-an-email", "password": "x", "full_name": ""})
    assert resp.status_code == 422
    body = resp.json()
    assert body["data"] is None
    assert "Traceback" not in str(body)


def test_login_rate_limited_after_five_attempts(real_app_client):
    for _ in range(5):
        real_app_client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    sixth = real_app_client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert sixth.status_code == 429
    body = sixth.json()
    assert body["data"] is None
    assert "message" in body["error"]
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_app_wiring.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.main'`

- [ ] **Step 3: Write app/main.py**

```python
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.api import admin, auth, profile
from app.config import settings
from app.core.rate_limit import limiter

app = FastAPI(title="AI Career Intelligence Platform API")
app.state.limiter = limiter

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"data": None, "error": {"message": exc.detail}})


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    # slowapi's own stock handler (`_rate_limit_exceeded_handler`) returns
    # `{"error": "Rate limit exceeded: ..."}` with no "data" key and a bare
    # string "error" — inconsistent with every other handler in this file.
    # A custom handler is needed to keep the 429 response in the same
    # {"data", "error"} envelope as everything else.
    return JSONResponse(
        status_code=429,
        content={"data": None, "error": {"message": f"Rate limit exceeded: {exc.detail}"}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # exc.errors() can embed raw exception objects (e.g. ctx.error for a
    # field_validator that raises ValueError) which plain JSONResponse
    # (json.dumps) can't serialize — jsonable_encoder converts those to
    # JSON-safe values the same way FastAPI's own default handler does.
    return JSONResponse(
        status_code=422,
        content={"data": None, "error": {"message": "Validation failed", "fields": jsonable_encoder(exc.errors())}},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"data": None, "error": {"message": "Internal server error"}})


app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(profile.router, prefix="/api/profile", tags=["profile"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_app_wiring.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Run the full backend test suite**

Run (from `backend/`): `pytest -v`
Expected: all tests from Tasks 1–11 pass (35+ passed, 0 failed).

- [ ] **Step 6: Manual smoke test**

Run: `uvicorn app.main:app --reload` (from `backend/`, with `.env` copied from `.env.example` and `JWT_SECRET` filled in)
Open: `http://localhost:8000/docs`
Expected: Swagger UI loads, listing `/api/auth/*`, `/api/profile`, `/api/admin/users`. Manually try `POST /api/auth/register` then `GET /api/auth/me` — confirm the envelope shape and that cookies are set (check via browser dev tools, Swagger UI itself doesn't show `Set-Cookie` well).

- [ ] **Step 7: Commit**

```bash
git add backend/app/main.py backend/tests/test_app_wiring.py
git commit -m "feat(backend): wire FastAPI app — CORS, security headers, rate limiting, error envelope"
```

---

## Frontend

The frontend proxies every request to the backend through its own Route
Handlers (`frontend/src/app/api/**/route.ts`), not directly from the
browser — this is the mechanism (not a change of plan) by which the
"FastAPI issues cookies" architecture from the spec actually works: FastAPI
sets `Set-Cookie`, and the Next.js route handler that called it must relay
that header back to the browser response, since the browser only ever talks
to Next.js.

### Task 12: Frontend scaffold — Next.js + TypeScript + Tailwind + shadcn/ui

**Files:**
- Create: `frontend/` (via `create-next-app`)
- Create: `frontend/.env.example`
- Modify: `frontend/src/app/globals.css` (shadcn init appends its tokens)
- Create: `frontend/components.json` (shadcn config, via init)

**Interfaces:**
- Consumes: nothing (first frontend task).
- Produces: a running Next.js dev server on port 3000; `frontend/src/components/ui/*` (shadcn primitives: `button`, `card`, `input`, `label`, `form`, `tooltip`) available for later tasks to import as `@/components/ui/button` etc.; `cn()` at `@/lib/utils` (shadcn init's class-merge helper, used by `Sidebar` in Task 16).

- [ ] **Step 1: Scaffold the Next.js app**

Run (from `E:\career-intel-platform`):

```bash
npx create-next-app@latest frontend --typescript --tailwind --eslint --app --src-dir --import-alias "@/*" --use-npm
```

Expected: `frontend/` created with `src/app/`, `package.json`, `tsconfig.json`, `tailwind.config.ts` (or `postcss.config.mjs` depending on the generator version — either is fine, don't hand-edit it).

- [ ] **Step 2: Initialize shadcn/ui**

Run (from `frontend/`):

```bash
npx shadcn@latest init --base radix --template next --force -y
```

`--base radix` is required, not optional: on `shadcn@^4.19.0`, plain `-d`/`--defaults` resolves to `--preset=base-nova`, which installs components built on `@base-ui/react` instead of Radix UI. Base UI's polymorphic-composition API is a `render={<Element />}` prop, not Radix's `asChild` boolean — and this plan's later frontend tasks use `<Button asChild>...</Button>` throughout. Discovered and fixed during Task 12's actual implementation (the wrong base was installed first, then corrected) — pinning the flag here so a from-scratch run doesn't repeat it.

Expected: creates `components.json` (with `"style"` reflecting a Radix-based preset, not `"base-nova"`), adds CSS variables to `src/app/globals.css`, creates `src/lib/utils.ts` (exports the `cn()` class-merge helper later tasks import from `@/lib/utils`), installs `class-variance-authority`, `clsx`, `tailwind-merge`, `lucide-react`.

- [ ] **Step 3: Add the shadcn primitives this phase needs**

Run (from `frontend/`):

```bash
npx shadcn@latest add button card input label form tooltip
```

Expected: `frontend/src/components/ui/{button,card,input,label,form,tooltip}.tsx` created.

- [ ] **Step 4: Write frontend/.env.example**

```text
# Server-only — never prefix with NEXT_PUBLIC_, the browser must never see
# the backend's direct address or bypass the cookie-forwarding proxy.
BACKEND_URL=http://localhost:8000
```

- [ ] **Step 5: Verify the dev server runs**

Run (from `frontend/`): `npm run dev`
Open: `http://localhost:3000`
Expected: default Next.js starter page renders with no console errors. Stop the server (Ctrl+C) once confirmed.

- [ ] **Step 6: Commit**

```bash
git add frontend
git commit -m "feat(frontend): scaffold Next.js + TypeScript + Tailwind + shadcn/ui"
```

---

### Task 13: API client lib + route handler proxies + shared types

**Files:**
- Create: `frontend/src/lib/api.ts`
- Create: `frontend/src/lib/proxy.ts`
- Create: `frontend/src/lib/types.ts`
- Create: `frontend/src/app/api/auth/register/route.ts`
- Create: `frontend/src/app/api/auth/login/route.ts`
- Create: `frontend/src/app/api/auth/logout/route.ts`
- Create: `frontend/src/app/api/auth/refresh/route.ts`
- Create: `frontend/src/app/api/auth/forgot-password/route.ts`
- Create: `frontend/src/app/api/auth/reset-password/route.ts`
- Create: `frontend/src/app/api/profile/route.ts`

**Interfaces:**
- Consumes: backend routes from Tasks 5–10 (`/api/auth/*`, `/api/profile`, `/api/admin/*`).
- Produces:
  - `backendFetch(path, init?) -> Promise<Response>` — forwards the incoming request's cookies to `BACKEND_URL`.
  - `serverGet<T>(path) -> Promise<ApiEnvelope<T>>` — for server components.
  - `proxyToBackend(backendPath, request, options?) -> Promise<NextResponse>` — for route handlers; relays status, body, and `Set-Cookie`.
  - `frontend/src/lib/types.ts` — `User { id, email, full_name, role, profile_completeness }`, `Profile { phone, location, current_role, target_roles, years_experience, industries, skills, preferred_countries, preferred_cities, remote_preference, salary_min, salary_max, salary_currency, job_types, work_authorization, completeness }`, `ApiEnvelope<T> { data: T | null, error: { message: string, fields?: unknown } | null }`.
  - Browser-reachable routes `POST /api/auth/{register,login,logout,refresh,forgot-password,reset-password}` and `PUT /api/profile` on the Next.js app itself, each proxying 1:1 to the matching backend route.

- [ ] **Step 1: Write frontend/src/lib/types.ts**

```typescript
export type ApiEnvelope<T> = {
  data: T | null;
  error: { message: string; fields?: unknown } | null;
};

export type UserRole = "USER" | "ADMIN";

export type User = {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  profile_completeness: number;
};

export type Profile = {
  phone: string | null;
  location: string | null;
  current_role: string | null;
  target_roles: string[];
  years_experience: number | null;
  industries: string[];
  skills: Record<string, string[]>;
  preferred_countries: string[];
  preferred_cities: string[];
  remote_preference: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  job_types: string[];
  work_authorization: string | null;
  completeness: number;
};
```

- [ ] **Step 2: Write frontend/src/lib/api.ts**

```typescript
import { cookies } from "next/headers";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * Low-level proxy fetch: forwards the incoming request's cookies to the
 * FastAPI backend and returns the raw Response so callers can relay
 * status, body, and Set-Cookie headers back to the browser unchanged.
 * Works from both server components and route handlers — `next/headers`
 * `cookies()` reads the current request in either context.
 */
export async function backendFetch(
  path: string,
  init: { method?: string; body?: unknown; csrf?: boolean } = {}
): Promise<Response> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  const requestHeaders: Record<string, string> = { "Content-Type": "application/json" };
  if (cookieHeader) requestHeaders["Cookie"] = cookieHeader;
  if (init.csrf) requestHeaders["X-Requested-With"] = "career-intel-frontend";

  return fetch(`${BACKEND_URL}${path}`, {
    method: init.method ?? "GET",
    headers: requestHeaders,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    cache: "no-store",
  });
}

/**
 * Convenience for server components: GET + parse the envelope. Never
 * throws on a 4xx/5xx — callers render an empty/error state instead of
 * crashing the page, per the spec's empty-state requirements.
 */
export async function serverGet<T>(path: string): Promise<{ status: number; body: import("./types").ApiEnvelope<T> }> {
  const res = await backendFetch(path);
  const body = (await res.json()) as import("./types").ApiEnvelope<T>;
  return { status: res.status, body };
}
```

- [ ] **Step 3: Write frontend/src/lib/proxy.ts**

```typescript
import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

/**
 * Proxies a browser request to the FastAPI backend and relays the
 * response back unchanged, including any Set-Cookie headers — this is
 * how httpOnly auth cookies issued by FastAPI reach the browser, since
 * the browser never calls the backend directly.
 */
export async function proxyToBackend(
  backendPath: string,
  request: NextRequest,
  options: { csrf?: boolean } = {}
): Promise<NextResponse> {
  const contentLength = request.headers.get("content-length");
  const body = contentLength && contentLength !== "0" ? await request.json() : undefined;

  const backendRes = await backendFetch(backendPath, {
    method: request.method,
    body,
    csrf: options.csrf,
  });

  const responseBody = await backendRes.text();
  const nextRes = new NextResponse(responseBody, { status: backendRes.status });
  nextRes.headers.set("Content-Type", "application/json");

  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }

  return nextRes;
}
```

- [ ] **Step 4: Write the six auth route handlers**

```typescript
// frontend/src/app/api/auth/register/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/register", request);
}
```

```typescript
// frontend/src/app/api/auth/login/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/login", request);
}
```

```typescript
// frontend/src/app/api/auth/logout/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/logout", request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/auth/refresh/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/refresh", request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/auth/forgot-password/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/forgot-password", request);
}
```

```typescript
// frontend/src/app/api/auth/reset-password/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/reset-password", request);
}
```

- [ ] **Step 5: Write the profile route handler**

```typescript
// frontend/src/app/api/profile/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function PUT(request: NextRequest) {
  return proxyToBackend("/api/profile", request, { csrf: true });
}
```

(`GET /api/profile` is not proxied here — server components fetch it directly via `serverGet`, per Task 18. Only mutating and cross-origin-sensitive calls need a browser-facing proxy route.)

- [ ] **Step 6: Manual verification**

Before starting the backend for the first time in a given checkout, make sure migrations have actually been applied — `alembic upgrade head` from `backend/` (Task 2, Step 11). A fresh `career_intel.db` with no tables produces `sqlite3.OperationalError: no such table: users` on the first real request; this bit both this task and Task 15's manual verification.

Terminal 1 (from `backend/`): `uvicorn app.main:app --reload`
Terminal 2 (from `frontend/`): `npm run dev`

Run:

```bash
curl -i -c cookies.txt -X POST http://localhost:3000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@example.com","password":"supersecret123","full_name":"Smoke Test"}'
```

Expected: `HTTP/1.1 201 Created`, response body `{"data":{"email":"smoke@example.com",...},"error":null}`, and `cookies.txt` now contains `access_token` and `refresh_token` rows — confirming the Next.js proxy relayed the backend's `Set-Cookie` headers correctly.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib frontend/src/app/api
git commit -m "feat(frontend): API client lib, backend proxy routes, shared types"
```

---

### Task 14: Landing page

**Files:**
- Modify: `frontend/src/app/page.tsx` (replace create-next-app default content)
- Create: `frontend/src/components/marketing/Hero.tsx`
- Create: `frontend/src/components/marketing/Features.tsx`
- Create: `frontend/src/components/marketing/HowItWorks.tsx`
- Create: `frontend/src/components/marketing/DashboardPreview.tsx`
- Create: `frontend/src/components/marketing/Pricing.tsx`
- Create: `frontend/src/components/marketing/Footer.tsx`

**Interfaces:**
- Consumes: `@/components/ui/{button,card}` (Task 12).
- Produces: `/` renders the full landing page; nothing later depends on this task's internals (leaf page).

- [ ] **Step 1: Write frontend/src/components/marketing/Hero.tsx**

```tsx
import Link from "next/link";
import { Button } from "@/components/ui/button";

export function Hero() {
  return (
    <section className="mx-auto flex max-w-5xl flex-col items-center gap-6 px-6 py-24 text-center">
      <span className="rounded-full border border-border px-3 py-1 text-xs font-medium text-muted-foreground">
        AI Career Intelligence
      </span>
      <h1 className="text-4xl font-semibold tracking-tight sm:text-6xl">
        Your AI-Powered Career Intelligence Platform
      </h1>
      <p className="max-w-2xl text-lg text-muted-foreground">
        Tailor your resume to any job description in seconds, and let AI
        surface the roles that actually fit your career profile — never
        fabricated, always traceable back to your real experience.
      </p>
      <div className="flex flex-wrap items-center justify-center gap-3">
        <Button asChild size="lg">
          <Link href="/register">Get Started</Link>
        </Button>
        <Button asChild size="lg" variant="outline">
          <Link href="#features">Explore Features</Link>
        </Button>
      </div>
    </section>
  );
}
```

- [ ] **Step 2: Write frontend/src/components/marketing/Features.tsx**

```tsx
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const FEATURES = [
  { title: "AI Resume Tailoring", description: "Rewrites and reorders your real experience to match a specific job description — never invents it." },
  { title: "ATS Optimization", description: "Clean, parseable formatting and keyword coverage scored against the job description." },
  { title: "Intelligent Job Matching", description: "Personalized match scores across skills, experience, education, and technology." },
  { title: "Multi-source Job Search", description: "Search across configured job providers from one dashboard." },
  { title: "Salary & Location Filters", description: "Filter by location, remote type, salary range, and experience level." },
  { title: "Job Match Scoring", description: "See exactly why a job matches — and what's missing — before you apply." },
  { title: "Excel Job Export", description: "Export matching jobs, with full descriptions, to a professionally formatted spreadsheet." },
  { title: "Career Profile Intelligence", description: "One structured profile built from your resume, reused across every search." },
];

export function Features() {
  return (
    <section id="features" className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">
        Everything you need to land the right role
      </h2>
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
        {FEATURES.map((feature) => (
          <Card key={feature.title}>
            <CardHeader>
              <CardTitle className="text-base">{feature.title}</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">{feature.description}</CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
```

- [ ] **Step 3: Write frontend/src/components/marketing/HowItWorks.tsx**

```tsx
const STEPS = [
  { step: "1", title: "Upload Resume", description: "Upload your master resume — PDF, DOCX, or TXT." },
  { step: "2", title: "Build Career Profile", description: "We extract a structured profile you can review and edit." },
  { step: "3", title: "Discover Matching Jobs", description: "See jobs ranked by how well they match your profile." },
  { step: "4", title: "Tailor Resume", description: "Generate a version of your resume targeted to one job description." },
  { step: "5", title: "Apply", description: "Download the ATS-ready PDF and apply on the source site." },
];

export function HowItWorks() {
  return (
    <section className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">How it works</h2>
      <div className="grid grid-cols-1 gap-8 sm:grid-cols-5">
        {STEPS.map((item) => (
          <div key={item.step} className="flex flex-col items-center text-center">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground">
              {item.step}
            </div>
            <h3 className="mb-1 font-medium">{item.title}</h3>
            <p className="text-sm text-muted-foreground">{item.description}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
```

- [ ] **Step 4: Write frontend/src/components/marketing/DashboardPreview.tsx**

```tsx
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function DashboardPreview() {
  return (
    <section className="mx-auto max-w-5xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">See it in action</h2>
      <Card className="overflow-hidden border-border/60 shadow-lg">
        <CardHeader className="border-b border-border/60 bg-muted/40">
          <CardTitle className="text-sm text-muted-foreground">Dashboard preview</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-4 p-6 sm:grid-cols-3">
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">Profile completeness</p>
            <p className="text-2xl font-semibold">72%</p>
          </div>
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">High-match jobs</p>
            <p className="text-2xl font-semibold">14</p>
          </div>
          <div className="rounded-lg border border-border/60 p-4">
            <p className="text-xs text-muted-foreground">Resumes tailored</p>
            <p className="text-2xl font-semibold">6</p>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
```

- [ ] **Step 5: Write frontend/src/components/marketing/Pricing.tsx**

```tsx
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const PLANS = [
  { name: "Free", price: "£0", description: "Career profile, resume tailoring, and job search essentials." },
  { name: "Pro", price: "Coming soon", description: "Higher search limits and advanced AI features." },
  { name: "Team", price: "Coming soon", description: "For career coaches and agencies managing multiple candidates." },
];

export function Pricing() {
  return (
    <section id="pricing" className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">Pricing</h2>
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-3">
        {PLANS.map((plan) => (
          <Card key={plan.name}>
            <CardHeader>
              <CardTitle>{plan.name}</CardTitle>
              <p className="text-2xl font-semibold">{plan.price}</p>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <p className="text-sm text-muted-foreground">{plan.description}</p>
              <Button variant={plan.name === "Free" ? "default" : "outline"} disabled={plan.name !== "Free"}>
                {plan.name === "Free" ? "Get Started" : "Coming soon"}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
```

- [ ] **Step 6: Write frontend/src/components/marketing/Footer.tsx**

```tsx
import Link from "next/link";

const LINKS = ["About", "Contact", "Privacy", "Terms", "Careers", "Help"];

export function Footer() {
  return (
    <footer className="border-t border-border/60 px-6 py-10">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 sm:flex-row">
        <p className="text-sm text-muted-foreground">© {new Date().getFullYear()} AI Career Intelligence Platform</p>
        <nav className="flex flex-wrap justify-center gap-4">
          {LINKS.map((label) => (
            <Link key={label} href="#" className="text-sm text-muted-foreground hover:text-foreground">
              {label}
            </Link>
          ))}
        </nav>
      </div>
    </footer>
  );
}
```

- [ ] **Step 7: Replace frontend/src/app/page.tsx**

```tsx
import { DashboardPreview } from "@/components/marketing/DashboardPreview";
import { Features } from "@/components/marketing/Features";
import { Footer } from "@/components/marketing/Footer";
import { Hero } from "@/components/marketing/Hero";
import { HowItWorks } from "@/components/marketing/HowItWorks";
import { Pricing } from "@/components/marketing/Pricing";

export default function LandingPage() {
  return (
    <main>
      <Hero />
      <Features />
      <HowItWorks />
      <DashboardPreview />
      <Pricing />
      <Footer />
    </main>
  );
}
```

- [ ] **Step 8: Manual verification**

Run (from `frontend/`): `npm run dev`
Open: `http://localhost:3000`
Expected: hero, feature grid, how-it-works steps, dashboard preview card, pricing cards, and footer all render with no console errors; "Get Started" links to `/register` (404 for now — Task 15 adds it).

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/page.tsx frontend/src/components/marketing
git commit -m "feat(frontend): landing page"
```

---

### Task 15: Register + Login pages (Vitest-tested validation)

**Files:**
- Create: `frontend/vitest.config.ts`
- Modify: `frontend/package.json` (add `"test": "vitest run"` script)
- Create: `frontend/src/lib/validation/auth.ts`
- Test: `frontend/src/lib/validation/auth.test.ts`
- Create: `frontend/src/components/auth/RegisterForm.tsx`
- Create: `frontend/src/components/auth/LoginForm.tsx`
- Create: `frontend/src/app/(public)/register/page.tsx`
- Create: `frontend/src/app/(public)/login/page.tsx`

**Interfaces:**
- Consumes: `@/components/ui/{button,input,form}` (12), `POST /api/auth/register`, `POST /api/auth/login` (13).
- Produces: `registerSchema, loginSchema, RegisterFormValues, LoginFormValues` from `@/lib/validation/auth`. Pages at `/register`, `/login`.

- [ ] **Step 1: Install form + testing dependencies**

Run (from `frontend/`):

```bash
npm install react-hook-form zod @hookform/resolvers
npm install -D vitest @vitejs/plugin-react jsdom
```

- [ ] **Step 2: Write frontend/vitest.config.ts**

```typescript
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom" },
  resolve: { alias: { "@": "/src" } },
});
```

- [ ] **Step 3: Add the test script to frontend/package.json**

In the `"scripts"` block, add:

```json
"test": "vitest run"
```

- [ ] **Step 4: Write the failing test**

```typescript
// frontend/src/lib/validation/auth.test.ts
import { describe, expect, it } from "vitest";

import { loginSchema, registerSchema } from "./auth";

describe("registerSchema", () => {
  it("accepts valid input", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(true);
  });

  it("rejects mismatched passwords", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "different123",
    });
    expect(result.success).toBe(false);
  });

  it("rejects passwords under 8 characters", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "jane@example.com",
      password: "short",
      confirm_password: "short",
    });
    expect(result.success).toBe(false);
  });

  it("rejects an invalid email", () => {
    const result = registerSchema.safeParse({
      full_name: "Jane Doe",
      email: "not-an-email",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a blank full name", () => {
    const result = registerSchema.safeParse({
      full_name: "   ",
      email: "jane@example.com",
      password: "supersecret123",
      confirm_password: "supersecret123",
    });
    expect(result.success).toBe(false);
  });
});

describe("loginSchema", () => {
  it("accepts valid input", () => {
    expect(loginSchema.safeParse({ email: "a@example.com", password: "x" }).success).toBe(true);
  });

  it("rejects an invalid email", () => {
    expect(loginSchema.safeParse({ email: "nope", password: "x" }).success).toBe(false);
  });

  it("rejects an empty password", () => {
    expect(loginSchema.safeParse({ email: "a@example.com", password: "" }).success).toBe(false);
  });
});
```

- [ ] **Step 5: Run test to verify it fails**

Run (from `frontend/`): `npm run test`
Expected: FAIL — cannot find module `./auth`.

- [ ] **Step 6: Write frontend/src/lib/validation/auth.ts**

```typescript
import { z } from "zod";

export const registerSchema = z
  .object({
    full_name: z.string().trim().min(1, "Full name is required"),
    email: z.string().trim().email("Enter a valid email address"),
    password: z.string().min(8, "Password must be at least 8 characters"),
    confirm_password: z.string(),
  })
  .refine((data) => data.password === data.confirm_password, {
    message: "Passwords do not match",
    path: ["confirm_password"],
  });

export type RegisterFormValues = z.infer<typeof registerSchema>;

export const loginSchema = z.object({
  email: z.string().trim().email("Enter a valid email address"),
  password: z.string().min(1, "Password is required"),
});

export type LoginFormValues = z.infer<typeof loginSchema>;
```

- [ ] **Step 7: Run test to verify it passes**

Run (from `frontend/`): `npm run test`
Expected: PASS (8 passed)

- [ ] **Step 8: Write frontend/src/components/auth/RegisterForm.tsx**

```tsx
"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { registerSchema, type RegisterFormValues } from "@/lib/validation/auth";

export function RegisterForm() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: "", email: "", password: "", confirm_password: "" },
  });

  async function onSubmit(values: RegisterFormValues) {
    setServerError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: values.email, password: values.password, full_name: values.full_name }),
      });
      const body = await res.json();
      if (!res.ok) {
        setServerError(body.error?.message ?? "Registration failed");
        return;
      }
      router.push("/dashboard");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="flex flex-col gap-4">
        <FormField
          control={form.control}
          name="full_name"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Full Name</FormLabel>
              <FormControl>
                <Input {...field} autoComplete="name" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="email"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Email</FormLabel>
              <FormControl>
                <Input {...field} type="email" autoComplete="email" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="new-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="confirm_password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Confirm Password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="new-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {serverError && <p className="text-sm text-destructive">{serverError}</p>}
        <Button type="submit" disabled={submitting}>
          {submitting ? "Creating account..." : "Create account"}
        </Button>
      </form>
    </Form>
  );
}
```

- [ ] **Step 9: Write frontend/src/components/auth/LoginForm.tsx**

```tsx
"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { loginSchema, type LoginFormValues } from "@/lib/validation/auth";

export function LoginForm() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  async function onSubmit(values: LoginFormValues) {
    setServerError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(values),
      });
      const body = await res.json();
      if (!res.ok) {
        setServerError(body.error?.message ?? "Invalid email or password");
        return;
      }
      router.push("/dashboard");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="flex flex-col gap-4">
        <FormField
          control={form.control}
          name="email"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Email</FormLabel>
              <FormControl>
                <Input {...field} type="email" autoComplete="email" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="current-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {serverError && <p className="text-sm text-destructive">{serverError}</p>}
        <Button type="submit" disabled={submitting}>
          {submitting ? "Signing in..." : "Sign in"}
        </Button>
      </form>
    </Form>
  );
}
```

- [ ] **Step 10: Write the two pages**

```tsx
// frontend/src/app/(public)/register/page.tsx
import Link from "next/link";

import { RegisterForm } from "@/components/auth/RegisterForm";

export default function RegisterPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <h1 className="mb-6 text-2xl font-semibold">Create your account</h1>
      <RegisterForm />
      <p className="mt-6 text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-foreground underline">
          Sign in
        </Link>
      </p>
    </main>
  );
}
```

```tsx
// frontend/src/app/(public)/login/page.tsx
import Link from "next/link";

import { LoginForm } from "@/components/auth/LoginForm";

export default function LoginPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <h1 className="mb-6 text-2xl font-semibold">Sign in</h1>
      <LoginForm />
      <p className="mt-6 text-center text-sm text-muted-foreground">
        Don&apos;t have an account?{" "}
        <Link href="/register" className="font-medium text-foreground underline">
          Create one
        </Link>
      </p>
    </main>
  );
}
```

- [ ] **Step 11: Manual verification**

With both servers running (Task 13, Step 6), open `http://localhost:3000/register`, submit the form with a new email. Expected: navigates toward `/dashboard` (404 is expected and fine — that page doesn't exist until Task 17); re-visiting `/register` and submitting the same email now shows "Email already registered" from `serverError`. Then open `/login` and sign in with those same credentials — same redirect behavior.

- [ ] **Step 12: Commit**

```bash
git add frontend/vitest.config.ts frontend/package.json frontend/src/lib/validation frontend/src/components/auth frontend/src/app/\(public\)
git commit -m "feat(frontend): register + login pages with validated forms"
```

---

### Task 16: Auth-guard middleware, `(app)` layout, and Sidebar

**Files:**
- Create: `frontend/src/middleware.ts`
- Create: `frontend/src/components/layout/Sidebar.tsx`
- Create: `frontend/src/app/(app)/layout.tsx`

**Interfaces:**
- Consumes: `serverGet<User>` (13), `User` type (13), `cn` util from `@/lib/utils` (generated by shadcn init in Task 12).
- Produces: every route under `(app)` (dashboard, profile, settings — Tasks 17–19) is wrapped by this layout and receives a rendered `Sidebar`; unauthenticated visits to `/dashboard`, `/profile`, `/settings`, or `/admin` redirect to `/login`.

- [ ] **Step 1: Write frontend/src/middleware.ts**

```typescript
import { NextRequest, NextResponse } from "next/server";

const PROTECTED_PREFIXES = ["/dashboard", "/profile", "/settings", "/admin"];

/**
 * UX-only redirect based on cookie presence — NOT the security boundary.
 * Edge middleware can't verify the JWT signature without extra crypto
 * setup, so a present-but-expired cookie still passes here; the real
 * check is the `/api/auth/me` call in `(app)/layout.tsx` below (which
 * hits the backend's actual JWT verification), and ultimately every
 * individual backend endpoint's own `get_current_user`/`require_role`
 * dependency, per the design spec's ownership/RBAC rules.
 */
export function middleware(request: NextRequest) {
  const isProtected = PROTECTED_PREFIXES.some((prefix) => request.nextUrl.pathname.startsWith(prefix));
  if (!isProtected) {
    return NextResponse.next();
  }

  if (!request.cookies.has("access_token")) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("redirect", request.nextUrl.pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*", "/profile/:path*", "/settings/:path*", "/admin/:path*"],
};
```

- [ ] **Step 2: Write frontend/src/components/layout/Sidebar.tsx**

```tsx
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type { User } from "@/lib/types";

type NavItem = { label: string; href: string; enabled: boolean };

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", enabled: true },
  { label: "My Resume", href: "/resume", enabled: false },
  { label: "Career Profile", href: "/profile", enabled: true },
  { label: "Find Jobs", href: "/jobs", enabled: false },
  { label: "Saved Jobs", href: "/saved-jobs", enabled: false },
  { label: "Applications", href: "/applications", enabled: false },
  { label: "Resume Tailor", href: "/tailor", enabled: false },
  { label: "Search History", href: "/search-history", enabled: false },
  { label: "Settings", href: "/settings", enabled: true },
];

export function Sidebar({ user }: { user: User }) {
  const pathname = usePathname();

  return (
    <TooltipProvider delayDuration={200}>
      <aside className="flex w-64 flex-col border-r border-border/60 p-4">
        <div className="mb-6 px-2">
          <p className="text-sm font-medium">{user.full_name}</p>
          <p className="text-xs text-muted-foreground">{user.email}</p>
        </div>
        <nav className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) =>
            item.enabled ? (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "rounded-md px-3 py-2 text-sm hover:bg-muted",
                  pathname === item.href && "bg-muted font-medium"
                )}
              >
                {item.label}
              </Link>
            ) : (
              <Tooltip key={item.href}>
                <TooltipTrigger asChild>
                  <span className="cursor-not-allowed rounded-md px-3 py-2 text-sm text-muted-foreground/50">
                    {item.label}
                  </span>
                </TooltipTrigger>
                <TooltipContent side="right">Coming soon</TooltipContent>
              </Tooltip>
            )
          )}
        </nav>
        {user.role === "ADMIN" && (
          <Link href="/admin" className="mt-6 rounded-md px-3 py-2 text-sm hover:bg-muted">
            Admin Portal
          </Link>
        )}
      </aside>
    </TooltipProvider>
  );
}
```

- [ ] **Step 3: Write frontend/src/app/(app)/layout.tsx**

```tsx
import { redirect } from "next/navigation";

import { Sidebar } from "@/components/layout/Sidebar";
import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data) {
    redirect("/login");
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar user={body.data} />
      <div className="flex-1">{children}</div>
    </div>
  );
}
```

- [ ] **Step 4: Manual verification**

With both servers running, open `http://localhost:3000/dashboard` in a fresh/incognito browser (no cookies). Expected: redirected to `/login?redirect=%2Fdashboard`. Log in via the form (Task 15); expected: lands on `/dashboard` (404 page is fine — Task 17 builds its content) with no redirect loop. Confirm the sidebar's disabled items (My Resume, Find Jobs, etc.) show a "Coming soon" tooltip on hover and are not clickable.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/middleware.ts frontend/src/components/layout frontend/src/app/\(app\)/layout.tsx
git commit -m "feat(frontend): auth-guard middleware, app layout, sidebar nav"
```

---

### Task 17: Dashboard page

**Files:**
- Create: `frontend/src/app/(app)/dashboard/page.tsx`

**Interfaces:**
- Consumes: `serverGet<User>` (13), `@/components/ui/{button,card}` (12).
- Produces: `/dashboard` page. Leaf page — nothing later depends on its internals.

- [ ] **Step 1: Write frontend/src/app/(app)/dashboard/page.tsx**

```tsx
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export default async function DashboardPage() {
  const { body } = await serverGet<User>("/api/auth/me");
  const user = body.data;
  const firstName = user?.full_name.split(" ")[0] ?? "there";

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">
        {greeting()}, {firstName}
      </h1>

      <div className="mb-8 grid grid-cols-1 gap-6 sm:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Profile completeness</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-3xl font-semibold">{user?.profile_completeness ?? 0}%</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Resume status</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">No resume uploaded yet</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-muted-foreground">Job discovery</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">0 jobs found so far</p>
          </CardContent>
        </Card>
      </div>

      <div className="mb-8 flex flex-col gap-3 rounded-lg border border-dashed border-border/60 p-6 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="font-medium">Your career profile is ready to grow.</p>
          <p className="text-sm text-muted-foreground">
            Complete your career profile, then unlock resume tailoring and job matching.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <Link href="/profile">Complete Career Profile</Link>
          </Button>
          <Button variant="outline" disabled title="Coming soon">
            Upload Resume
          </Button>
          <Button variant="outline" disabled title="Coming soon">
            Find Matching Jobs
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm text-muted-foreground">Recent activity</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Nothing here yet — activity like resume uploads and job searches will show up here once those
            features ship.
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
```

- [ ] **Step 2: Manual verification**

Log in, land on `/dashboard`. Expected: greeting uses your first name, profile completeness reads 0% (no profile yet), resume/job cards show empty states, "Complete Career Profile" links to `/profile`, the other two buttons are visibly disabled.

- [ ] **Step 3: Commit**

```bash
git add "frontend/src/app/(app)/dashboard"
git commit -m "feat(frontend): dashboard page"
```

---

### Task 18: Career Profile page

**Files:**
- Create: `frontend/src/lib/validation/profile.ts`
- Test: `frontend/src/lib/validation/profile.test.ts`
- Create: `frontend/src/components/profile/ProfileForm.tsx`
- Create: `frontend/src/app/(app)/profile/page.tsx`

**Interfaces:**
- Consumes: `serverGet<Profile>` (13), `Profile` type (13), `PUT /api/profile` route (13), `@/components/ui/{input,label,button}` (12).
- Produces: `profileFormSchema, ProfileFormValues, toFormValues, toProfileUpdatePayload` from `@/lib/validation/profile`. `/profile` page.

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/lib/validation/profile.test.ts
import { describe, expect, it } from "vitest";

import { toFormValues, toProfileUpdatePayload, type ProfileFormValues } from "./profile";

const FULL_FORM_VALUES: ProfileFormValues = {
  phone: "",
  location: "London",
  current_role: "Data Scientist",
  target_roles: "AI Engineer, ML Engineer",
  years_experience: "5",
  industries: "Tech, Finance",
  skills_programming: "Python, SQL",
  skills_data: "",
  skills_cloud: "AWS",
  skills_ai_ml: "",
  skills_databases: "",
  skills_tools: "",
  preferred_countries: "UK",
  preferred_cities: "London, Manchester",
  remote_preference: "remote",
  salary_min: "50000",
  salary_max: "80000",
  salary_currency: "GBP",
  job_types: "full_time",
  work_authorization: "",
};

describe("toProfileUpdatePayload", () => {
  it("splits comma-separated fields into trimmed arrays", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.target_roles).toEqual(["AI Engineer", "ML Engineer"]);
    expect(payload.skills.programming).toEqual(["Python", "SQL"]);
    expect(payload.skills.data).toEqual([]);
  });

  it("converts numeric strings to numbers", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.years_experience).toBe(5);
    expect(payload.salary_min).toBe(50000);
  });

  it("converts blank strings to null, not empty strings", () => {
    const payload = toProfileUpdatePayload(FULL_FORM_VALUES);
    expect(payload.phone).toBeNull();
    expect(payload.work_authorization).toBeNull();
  });
});

describe("toFormValues", () => {
  it("round-trips through toProfileUpdatePayload", () => {
    const profile = {
      phone: "+44 123",
      location: "London",
      current_role: "Data Scientist",
      target_roles: ["AI Engineer"],
      years_experience: 5,
      industries: ["Tech"],
      skills: { programming: ["Python"], data: [], cloud: [], ai_ml: [], databases: [], tools: [] },
      preferred_countries: ["UK"],
      preferred_cities: ["London"],
      remote_preference: "remote",
      salary_min: 50000,
      salary_max: 80000,
      salary_currency: "GBP",
      job_types: ["full_time"],
      work_authorization: null,
    };
    const formValues = toFormValues(profile);
    const payload = toProfileUpdatePayload(formValues);
    expect(payload.target_roles).toEqual(["AI Engineer"]);
    expect(payload.skills.programming).toEqual(["Python"]);
    expect(payload.salary_min).toBe(50000);
    expect(payload.work_authorization).toBeNull();
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `frontend/`): `npm run test`
Expected: FAIL — cannot find module `./profile`.

- [ ] **Step 3: Write frontend/src/lib/validation/profile.ts**

```typescript
import { z } from "zod";

export const profileFormSchema = z.object({
  phone: z.string(),
  location: z.string(),
  current_role: z.string(),
  target_roles: z.string(),
  years_experience: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  industries: z.string(),
  skills_programming: z.string(),
  skills_data: z.string(),
  skills_cloud: z.string(),
  skills_ai_ml: z.string(),
  skills_databases: z.string(),
  skills_tools: z.string(),
  preferred_countries: z.string(),
  preferred_cities: z.string(),
  remote_preference: z.string(),
  salary_min: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  salary_max: z.string().refine((v) => v === "" || /^\d+$/.test(v), "Enter a whole number"),
  salary_currency: z.string(),
  job_types: z.string(),
  work_authorization: z.string(),
});

export type ProfileFormValues = z.infer<typeof profileFormSchema>;

type BackendProfile = {
  phone: string | null;
  location: string | null;
  current_role: string | null;
  target_roles: string[];
  years_experience: number | null;
  industries: string[];
  skills: Record<string, string[]>;
  preferred_countries: string[];
  preferred_cities: string[];
  remote_preference: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  job_types: string[];
  work_authorization: string | null;
};

function toList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function toNumberOrNull(value: string): number | null {
  return value === "" ? null : Number(value);
}

function toStringOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** Converts flat form strings into the shape the backend's ProfileUpdate
 * schema expects (arrays, a nested skills dict, numbers-or-null). */
export function toProfileUpdatePayload(values: ProfileFormValues) {
  return {
    phone: toStringOrNull(values.phone),
    location: toStringOrNull(values.location),
    current_role: toStringOrNull(values.current_role),
    target_roles: toList(values.target_roles),
    years_experience: toNumberOrNull(values.years_experience),
    industries: toList(values.industries),
    skills: {
      programming: toList(values.skills_programming),
      data: toList(values.skills_data),
      cloud: toList(values.skills_cloud),
      ai_ml: toList(values.skills_ai_ml),
      databases: toList(values.skills_databases),
      tools: toList(values.skills_tools),
    },
    preferred_countries: toList(values.preferred_countries),
    preferred_cities: toList(values.preferred_cities),
    remote_preference: toStringOrNull(values.remote_preference),
    salary_min: toNumberOrNull(values.salary_min),
    salary_max: toNumberOrNull(values.salary_max),
    salary_currency: toStringOrNull(values.salary_currency),
    job_types: toList(values.job_types),
    work_authorization: toStringOrNull(values.work_authorization),
  };
}

/** Converts a Profile from the backend into flat form strings for
 * initializing the edit form. */
export function toFormValues(profile: BackendProfile): ProfileFormValues {
  return {
    phone: profile.phone ?? "",
    location: profile.location ?? "",
    current_role: profile.current_role ?? "",
    target_roles: profile.target_roles.join(", "),
    years_experience: profile.years_experience?.toString() ?? "",
    industries: profile.industries.join(", "),
    skills_programming: (profile.skills.programming ?? []).join(", "),
    skills_data: (profile.skills.data ?? []).join(", "),
    skills_cloud: (profile.skills.cloud ?? []).join(", "),
    skills_ai_ml: (profile.skills.ai_ml ?? []).join(", "),
    skills_databases: (profile.skills.databases ?? []).join(", "),
    skills_tools: (profile.skills.tools ?? []).join(", "),
    preferred_countries: profile.preferred_countries.join(", "),
    preferred_cities: profile.preferred_cities.join(", "),
    remote_preference: profile.remote_preference ?? "",
    salary_min: profile.salary_min?.toString() ?? "",
    salary_max: profile.salary_max?.toString() ?? "",
    salary_currency: profile.salary_currency ?? "",
    job_types: profile.job_types.join(", "),
    work_authorization: profile.work_authorization ?? "",
  };
}
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `frontend/`): `npm run test`
Expected: PASS (all previous + 4 new = 20 passed)

- [ ] **Step 5: Write frontend/src/components/profile/ProfileForm.tsx**

```tsx
"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Profile } from "@/lib/types";
import {
  profileFormSchema,
  toFormValues,
  toProfileUpdatePayload,
  type ProfileFormValues,
} from "@/lib/validation/profile";

function Field({
  name,
  label,
  register,
  error,
  placeholder,
}: {
  name: keyof ProfileFormValues;
  label: string;
  register: ReturnType<typeof useForm<ProfileFormValues>>["register"];
  error?: string;
  placeholder?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={name}>{label}</Label>
      <Input id={name} placeholder={placeholder} {...register(name)} />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}

export function ProfileForm({ profile }: { profile: Profile }) {
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProfileFormValues>({
    resolver: zodResolver(profileFormSchema),
    defaultValues: toFormValues(profile),
  });

  async function onSubmit(values: ProfileFormValues) {
    setStatus("saving");
    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(toProfileUpdatePayload(values)),
    });
    setStatus(res.ok ? "saved" : "error");
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-10">
      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Personal</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="phone" label="Phone" register={register} error={errors.phone?.message} />
          <Field name="location" label="Location" register={register} error={errors.location?.message} />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Professional</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="current_role" label="Current role" register={register} error={errors.current_role?.message} />
          <Field
            name="years_experience"
            label="Years of experience"
            register={register}
            error={errors.years_experience?.message}
          />
          <Field
            name="target_roles"
            label="Target roles"
            placeholder="AI Engineer, ML Engineer"
            register={register}
            error={errors.target_roles?.message}
          />
          <Field
            name="industries"
            label="Industries"
            placeholder="Tech, Finance"
            register={register}
            error={errors.industries?.message}
          />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Skills</h2>
        <p className="text-sm text-muted-foreground">Comma-separated, grouped by category.</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field name="skills_programming" label="Programming" register={register} error={errors.skills_programming?.message} />
          <Field name="skills_data" label="Data" register={register} error={errors.skills_data?.message} />
          <Field name="skills_cloud" label="Cloud" register={register} error={errors.skills_cloud?.message} />
          <Field name="skills_ai_ml" label="AI / ML" register={register} error={errors.skills_ai_ml?.message} />
          <Field name="skills_databases" label="Databases" register={register} error={errors.skills_databases?.message} />
          <Field name="skills_tools" label="Tools" register={register} error={errors.skills_tools?.message} />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-medium">Preferences</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field
            name="preferred_countries"
            label="Preferred countries"
            placeholder="UK, Ireland"
            register={register}
            error={errors.preferred_countries?.message}
          />
          <Field
            name="preferred_cities"
            label="Preferred cities"
            placeholder="London, Manchester"
            register={register}
            error={errors.preferred_cities?.message}
          />
          <Field
            name="remote_preference"
            label="Remote preference"
            placeholder="remote, hybrid, onsite, or any"
            register={register}
            error={errors.remote_preference?.message}
          />
          <Field
            name="job_types"
            label="Job types"
            placeholder="full_time, contract"
            register={register}
            error={errors.job_types?.message}
          />
          <Field name="salary_min" label="Salary min" register={register} error={errors.salary_min?.message} />
          <Field name="salary_max" label="Salary max" register={register} error={errors.salary_max?.message} />
          <Field
            name="salary_currency"
            label="Salary currency"
            placeholder="GBP"
            register={register}
            error={errors.salary_currency?.message}
          />
          <Field
            name="work_authorization"
            label="Work authorization"
            register={register}
            error={errors.work_authorization?.message}
          />
        </div>
      </section>

      <div className="flex items-center gap-3">
        <Button type="submit" disabled={status === "saving"}>
          {status === "saving" ? "Saving..." : "Save profile"}
        </Button>
        {status === "saved" && <p className="text-sm text-muted-foreground">Saved.</p>}
        {status === "error" && <p className="text-sm text-destructive">Couldn&apos;t save — try again.</p>}
      </div>
    </form>
  );
}
```

- [ ] **Step 6: Write frontend/src/app/(app)/profile/page.tsx**

```tsx
import { ProfileForm } from "@/components/profile/ProfileForm";
import { serverGet } from "@/lib/api";
import type { Profile } from "@/lib/types";

const EMPTY_PROFILE: Profile = {
  phone: null,
  location: null,
  current_role: null,
  target_roles: [],
  years_experience: null,
  industries: [],
  skills: {},
  preferred_countries: [],
  preferred_cities: [],
  remote_preference: null,
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  job_types: [],
  work_authorization: null,
  completeness: 0,
};

export default async function ProfilePage() {
  const { body } = await serverGet<Profile>("/api/profile");
  const profile = body.data ?? EMPTY_PROFILE;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Career Profile</h1>
      <p className="mb-8 text-sm text-muted-foreground">{profile.completeness}% complete</p>
      <ProfileForm profile={profile} />
    </main>
  );
}
```

- [ ] **Step 7: Manual verification**

Open `/profile`, fill in a few fields (e.g. Location, Current role, Programming skills), click "Save profile". Expected: "Saved." message appears; reloading the page shows the same values persisted (fetched fresh from the backend); the dashboard's profile completeness percentage (Task 17) increases to match.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/lib/validation/profile.ts frontend/src/lib/validation/profile.test.ts frontend/src/components/profile "frontend/src/app/(app)/profile"
git commit -m "feat(frontend): career profile page"
```

---

### Task 19: Backend — change-password + deactivate-account endpoints

Added during this plan's self-review: the design spec's Settings page (section 6) always required password-change and delete-account UI, but its original API list (section 5) omitted the backend routes — fixed in the spec doc and covered here.

**Files:**
- Modify: `backend/app/schemas/auth.py` (add `ChangePasswordRequest`)
- Modify: `backend/app/api/auth.py` (append two routes)
- Test: `backend/tests/test_auth_account.py`

**Interfaces:**
- Consumes: `app.api.auth.router, _clear_auth_cookies` (5), `app.core.security.verify_password, hash_password` (3), `app.models.token.RefreshToken` (2).
- Produces: `POST /change-password`, `POST /deactivate` added to `app.api.auth.router`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_auth_account.py
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.database import get_db

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/auth")
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def _register(client, email="account@example.com", password="oldpassword1"):
    return client.post("/api/auth/register", json={"email": email, "password": password, "full_name": "A"})


def test_change_password_requires_csrf(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password", json={"current_password": "oldpassword1", "new_password": "newpassword1"}
    )
    assert resp.status_code == 403


def test_change_password_wrong_current_password_rejected(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "wrongpassword", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 401


def test_change_password_success_and_old_password_stops_working(client):
    _register(client)
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["changed"] is True

    old_login = client.post("/api/auth/login", json={"email": "account@example.com", "password": "oldpassword1"})
    assert old_login.status_code == 401

    new_login = client.post("/api/auth/login", json={"email": "account@example.com", "password": "newpassword1"})
    assert new_login.status_code == 200


def test_change_password_revokes_refresh_token_and_clears_cookies(client):
    _register(client, email="revoke-on-change@example.com")
    resp = client.post(
        "/api/auth/change-password",
        json={"current_password": "oldpassword1", "new_password": "newpassword1"},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert "access_token" not in client.cookies
    assert "refresh_token" not in client.cookies

    # The refresh token issued at registration must be dead now, even
    # though it was never explicitly logged out.
    refresh_resp = client.post("/api/auth/refresh", headers=CSRF)
    assert refresh_resp.status_code == 401


def test_deactivate_requires_auth(client):
    resp = client.post("/api/auth/deactivate", headers=CSRF)
    assert resp.status_code == 401


def test_deactivate_soft_deletes_and_blocks_future_login(client):
    _register(client, email="deactivate@example.com")
    resp = client.post("/api/auth/deactivate", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["deactivated"] is True

    login_resp = client.post("/api/auth/login", json={"email": "deactivate@example.com", "password": "oldpassword1"})
    assert login_resp.status_code == 403


def test_deactivate_revokes_refresh_token(client):
    _register(client, email="revoke@example.com")
    client.post("/api/auth/deactivate", headers=CSRF)
    refresh_resp = client.post("/api/auth/refresh", headers=CSRF)
    assert refresh_resp.status_code == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_auth_account.py -v`
Expected: FAIL — `404 Not Found` for `/api/auth/change-password`.

- [ ] **Step 3: Append ChangePasswordRequest to app/schemas/auth.py**

```python
class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v
```

- [ ] **Step 4: Append to app/api/auth.py**

Add this import to the existing import block:

```python
from app.schemas.auth import ChangePasswordRequest
```

Append these two routes at the end of the file:

```python
@router.post("/change-password", dependencies=[Depends(require_csrf_header)])
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")

    current_user.password_hash = hash_password(payload.new_password)

    # Revoke every active refresh token for this account — including the
    # session making this request — so a changed password actually ends
    # existing sessions rather than leaving them able to silently refresh
    # indefinitely. Mirrors /deactivate's revocation query exactly; caught
    # during Task 19's review as an account-security gap in the original
    # design (changing a password commonly follows a suspected
    # compromise, so leaving other sessions alive defeats the point).
    active_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in active_tokens:
        token.revoked_at = now

    db.add(
        AuditLog(user_id=current_user.id, action="password_change", target_type="user", target_id=current_user.id)
    )
    db.commit()

    _clear_auth_cookies(response)
    return {"data": {"changed": True}, "error": None}


@router.post("/deactivate", dependencies=[Depends(require_csrf_header)])
def deactivate_account(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.is_active = False
    active_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for token in active_tokens:
        token.revoked_at = now
    db.add(
        AuditLog(
            user_id=current_user.id, action="account_deactivated", target_type="user", target_id=current_user.id
        )
    )
    db.commit()

    _clear_auth_cookies(response)
    return {"data": {"deactivated": True}, "error": None}
```

- [ ] **Step 5: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_auth_account.py -v`
Expected: PASS (7 passed)

- [ ] **Step 6: Run the full backend suite again**

Run (from `backend/`): `pytest -v`
Expected: all tests pass (49+ passed, 0 failed).

- [ ] **Step 7: Commit**

```bash
git add backend/app/schemas/auth.py backend/app/api/auth.py backend/tests/test_auth_account.py
git commit -m "feat(backend): change-password + deactivate-account endpoints"
```

---

### Task 20: Settings page (frontend)

**Files:**
- Modify: `frontend/src/lib/validation/auth.ts` (add `changePasswordSchema`)
- Modify: `frontend/src/lib/validation/auth.test.ts` (add its tests)
- Create: `frontend/src/app/api/auth/change-password/route.ts`
- Create: `frontend/src/app/api/auth/deactivate/route.ts`
- Create: `frontend/src/components/settings/ChangePasswordForm.tsx`
- Create: `frontend/src/components/settings/DeleteAccountSection.tsx`
- Create: `frontend/src/app/(app)/settings/page.tsx`

**Interfaces:**
- Consumes: `proxyToBackend` (13), `POST /api/auth/change-password`, `POST /api/auth/deactivate` (19), `@/components/ui/{button,input,form}` (12).
- Produces: `changePasswordSchema, ChangePasswordFormValues` from `@/lib/validation/auth`. `/settings` page.

- [ ] **Step 1: Write the failing test (append to existing file)**

Append to `frontend/src/lib/validation/auth.test.ts`:

```typescript
import { changePasswordSchema } from "./auth";

describe("changePasswordSchema", () => {
  it("accepts matching, sufficiently long passwords", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "newpassword1",
      confirm_new_password: "newpassword1",
    });
    expect(result.success).toBe(true);
  });

  it("rejects mismatched confirmation", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "newpassword1",
      confirm_new_password: "different1",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a short new password", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "oldpassword1",
      new_password: "short",
      confirm_new_password: "short",
    });
    expect(result.success).toBe(false);
  });

  it("rejects a blank current password", () => {
    const result = changePasswordSchema.safeParse({
      current_password: "",
      new_password: "newpassword1",
      confirm_new_password: "newpassword1",
    });
    expect(result.success).toBe(false);
  });
});
```

(Merge the new `import { changePasswordSchema } from "./auth";` into the existing `import { loginSchema, registerSchema } from "./auth";` line at the top of the file instead of adding a second import statement — end with a single `import { changePasswordSchema, loginSchema, registerSchema } from "./auth";`.)

- [ ] **Step 2: Run test to verify it fails**

Run (from `frontend/`): `npm run test`
Expected: FAIL — `changePasswordSchema` is not exported from `./auth`.

- [ ] **Step 3: Append to frontend/src/lib/validation/auth.ts**

```typescript
export const changePasswordSchema = z
  .object({
    current_password: z.string().min(1, "Current password is required"),
    new_password: z.string().min(8, "Password must be at least 8 characters"),
    confirm_new_password: z.string(),
  })
  .refine((data) => data.new_password === data.confirm_new_password, {
    message: "Passwords do not match",
    path: ["confirm_new_password"],
  });

export type ChangePasswordFormValues = z.infer<typeof changePasswordSchema>;
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `frontend/`): `npm run test`
Expected: PASS (all previous + 4 new = 24 passed)

- [ ] **Step 5: Write the two new proxy routes**

```typescript
// frontend/src/app/api/auth/change-password/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/change-password", request, { csrf: true });
}
```

```typescript
// frontend/src/app/api/auth/deactivate/route.ts
import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/deactivate", request, { csrf: true });
}
```

- [ ] **Step 6: Write frontend/src/components/settings/ChangePasswordForm.tsx**

```tsx
"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { changePasswordSchema, type ChangePasswordFormValues } from "@/lib/validation/auth";

export function ChangePasswordForm() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<ChangePasswordFormValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { current_password: "", new_password: "", confirm_new_password: "" },
  });

  async function onSubmit(values: ChangePasswordFormValues) {
    setServerError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/auth/change-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: values.current_password, new_password: values.new_password }),
      });
      const body = await res.json();
      if (!res.ok) {
        setServerError(body.error?.message ?? "Couldn't change password");
        return;
      }
      // The backend revokes every session (including this one) on a
      // successful password change, so the user needs to sign back in —
      // send them to /login rather than pretending they're still authed.
      router.push("/login");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="flex flex-col gap-4">
        <FormField
          control={form.control}
          name="current_password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Current password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="current-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="new_password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>New password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="new-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="confirm_new_password"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Confirm new password</FormLabel>
              <FormControl>
                <Input {...field} type="password" autoComplete="new-password" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {serverError && <p className="text-sm text-destructive">{serverError}</p>}
        <Button type="submit" disabled={submitting} className="self-start">
          {submitting ? "Updating..." : "Update password"}
        </Button>
      </form>
    </Form>
  );
}
```

- [ ] **Step 7: Write frontend/src/components/settings/DeleteAccountSection.tsx**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";

export function DeleteAccountSection() {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirmedDelete() {
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/auth/deactivate", { method: "POST" });
      if (!res.ok) {
        const body = await res.json();
        setError(body.error?.message ?? "Couldn't delete account");
        return;
      }
      router.push("/");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  if (!confirming) {
    return (
      <Button variant="destructive" onClick={() => setConfirming(true)} className="self-start">
        Delete account
      </Button>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm font-medium">Are you sure? This signs you out immediately.</p>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex gap-3">
        <Button variant="destructive" onClick={handleConfirmedDelete} disabled={submitting}>
          {submitting ? "Deleting..." : "Yes, delete my account"}
        </Button>
        <Button variant="outline" onClick={() => setConfirming(false)} disabled={submitting}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
```

Note: this deliberately avoids the native browser `confirm()` dialog (not accessible, not stylable) in favor of an inline two-step confirmation, per the design spec's accessible-confirmation-dialog requirement.

- [ ] **Step 8: Write frontend/src/app/(app)/settings/page.tsx**

```tsx
import { ChangePasswordForm } from "@/components/settings/ChangePasswordForm";
import { DeleteAccountSection } from "@/components/settings/DeleteAccountSection";

export default function SettingsPage() {
  return (
    <main className="mx-auto max-w-2xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Settings</h1>

      <section className="mb-12 flex flex-col gap-4">
        <h2 className="text-lg font-medium">Password</h2>
        <ChangePasswordForm />
      </section>

      <section className="flex flex-col gap-4 rounded-lg border border-destructive/30 p-6">
        <h2 className="text-lg font-medium text-destructive">Delete account</h2>
        <p className="text-sm text-muted-foreground">
          This deactivates your account and signs you out. Your data is retained per our privacy settings, not
          immediately erased.
        </p>
        <DeleteAccountSection />
      </section>
    </main>
  );
}
```

- [ ] **Step 9: Manual verification**

Open `/settings`. Change password with the wrong current password — expect an inline error. Change it correctly — expect a redirect to `/login` (the backend revokes every session on a successful change, this one included), then log back in with the new password to confirm it took effect. Separately, on a throwaway test account, click "Delete account" → "Yes, delete my account" — expect redirect to `/`, and confirm `/dashboard` now redirects to `/login` (session cookies were cleared) and that account can no longer log in.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/lib/validation/auth.ts frontend/src/lib/validation/auth.test.ts frontend/src/app/api/auth/change-password frontend/src/app/api/auth/deactivate frontend/src/components/settings "frontend/src/app/(app)/settings"
git commit -m "feat(frontend): settings page — change password, delete account"
```

---

### Task 21: Admin shell stub + role guard

Per the design spec (section 29 of the master prompt), the admin portal is a completely separate section — so this lives at `frontend/src/app/admin/` (a real URL segment), not inside the `(app)` route group with the regular sidebar.

**Files:**
- Create: `frontend/src/app/admin/layout.tsx`
- Create: `frontend/src/app/admin/page.tsx`

**Interfaces:**
- Consumes: `serverGet<User>` (13), `serverGet` for `GET /api/admin/users` (13, backed by Task 10).
- Produces: `/admin` — visible only to `role === "ADMIN"`, redirects everyone else to `/dashboard`. Leaf feature — nothing later depends on its internals.

- [ ] **Step 1: Write frontend/src/app/admin/layout.tsx**

```tsx
import { redirect } from "next/navigation";

import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data || body.data.role !== "ADMIN") {
    redirect("/dashboard");
  }

  return <div className="min-h-screen">{children}</div>;
}
```

- [ ] **Step 2: Write frontend/src/app/admin/page.tsx**

```tsx
import { serverGet } from "@/lib/api";

type AdminUserRow = {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
};

export default async function AdminUsersPage() {
  const { body } = await serverGet<AdminUserRow[]>("/api/admin/users");
  const users = body.data ?? [];

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Users</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Read-only for now — enable/disable, role changes, and usage analytics ship in a later phase.
      </p>
      <div className="overflow-x-auto rounded-lg border border-border/60">
        <table className="w-full text-sm">
          <thead className="bg-muted/40 text-left">
            <tr>
              <th className="px-4 py-2 font-medium">Email</th>
              <th className="px-4 py-2 font-medium">Name</th>
              <th className="px-4 py-2 font-medium">Role</th>
              <th className="px-4 py-2 font-medium">Active</th>
              <th className="px-4 py-2 font-medium">Joined</th>
              <th className="px-4 py-2 font-medium">Last login</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                  No users yet.
                </td>
              </tr>
            ) : (
              users.map((user) => (
                <tr key={user.id} className="border-t border-border/60">
                  <td className="px-4 py-2">{user.email}</td>
                  <td className="px-4 py-2">{user.full_name}</td>
                  <td className="px-4 py-2">{user.role}</td>
                  <td className="px-4 py-2">{user.is_active ? "Yes" : "No"}</td>
                  <td className="px-4 py-2">{new Date(user.created_at).toLocaleDateString()}</td>
                  <td className="px-4 py-2">
                    {user.last_login_at ? new Date(user.last_login_at).toLocaleDateString() : "Never"}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </main>
  );
}
```

- [ ] **Step 3: Manual verification**

Log in as a regular USER, visit `/admin` directly. Expected: redirected to `/dashboard`. Promote a user to ADMIN directly in the dev DB (`sqlite3 backend/career_intel.db "UPDATE users SET role='ADMIN' WHERE email='you@example.com';"`), log out and back in, visit `/admin` again. Expected: the users table renders with at least the account(s) created during this plan's manual verification steps; the Sidebar (Task 16) now also shows an "Admin Portal" link.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/admin
git commit -m "feat(frontend): admin shell — role-guarded users list"
```

---

## Final Verification (whole plan)

- [ ] **Backend:** from `backend/`, run `pytest -v` — expect 40+ tests passing, 0 failing.
- [ ] **Frontend:** from `frontend/`, run `npm run test` — expect 24+ tests passing, 0 failing.
- [ ] **Frontend build:** from `frontend/`, run `npm run build` — expect a successful production build with no type errors.
- [ ] **End-to-end manual walkthrough:** with both servers running, in a fresh browser profile: register → land on dashboard → complete career profile → see completeness % update on dashboard → change password → log out → log back in with new password → visit `/settings` and delete the account → confirm login now fails for that account. Separately, promote one account to ADMIN and confirm `/admin` is reachable only for it.

---

## Post-Phase-1 Follow-Ups (from the final whole-branch review)

All 21 tasks were implemented and individually reviewed; a final whole-branch review (most capable model, full-system security trace) then found 4 Critical issues only visible across task boundaries — all four were fixed and verified live in commit `21e7db5` before Phase 1 was considered done: an unguarded `dev_reset_token` in `/forgot-password` (production account-takeover + email-enumeration oracle), a rate limiter keyed on the Next.js proxy's own IP instead of the real client's (collapsed into one global bucket for the whole platform), and no sign-out control anywhere in the frontend despite the backend/proxy/tests all existing.

The same review found 8 Important and ~17 Minor issues explicitly scoped as follow-up work, not merge-blockers, for whichever spec/plan covers the next hardening pass or Phase 2:

- **Refresh-token flow is unreachable from the frontend** — nothing ever calls `/api/auth/refresh`; sessions die at 15 minutes even though a valid 7-day refresh token exists. Needs: on a 401 from `/me`, attempt a refresh before redirecting to `/login`.
- **`/reset-password` doesn't revoke existing sessions** the way `/change-password` was fixed to (Task 19) — the one flow whose entire purpose is recovering a compromised account leaves every other session alive.
- **No `max_length` on Pydantic schemas** matching the actual column widths — SQLite ignores VARCHAR length so every test passes, but Postgres will 500. Needs a schema audit before any Postgres deploy.
- **Email is case-sensitive** everywhere (`Alice@x.com` and `alice@x.com` are different accounts) — normalize to lowercase in the Pydantic schemas before every lookup/insert.
- **`ENV` defaults to `"development"`** rather than `"production"` — a deploy that forgets to set it ships insecure (non-`secure`) cookies. Security defaults should fail closed.
- **Argon2 used for O(n) unauthenticated token verification** on `/refresh`, `/logout`, `/reset-password` — an attacker sending garbage cookies forces N memory-hard hash operations per request with no rate limit on two of the three routes. Needs a fast (SHA-256) lookup hash alongside the argon2 one, plus a rate limit on `/reset-password`.
- **Alembic migration is never exercised by any test** — `tests/conftest.py` builds schema via `Base.metadata.create_all`, so migration drift (including the already-known missing Postgres `DROP TYPE` on downgrade) is undetectable.
- **Systemic test gaps**: no test asserts a single cookie attribute (`httponly`/`secure`/`samesite`/`path` are Global Constraints and entirely unverified); no automated end-to-end chain through the wired app; the 16 Vitest tests cover only pure zod schemas, nothing exercises `proxy.ts`/`api.ts`/`middleware.ts` directly.

Minor items (naive-vs-aware datetime columns causing a timezone bug in `admin/page.tsx`'s date rendering, `deep-link redirect param` collected by middleware but ignored by `LoginForm`, unhandled `fetch` rejections across all four client forms, admin listing has no pagination, docs/README gaps, and more) are recorded in the full review output — regenerate by re-running the same review-package + reviewer prompt against this branch if a fresh copy is needed, or start the next spec from this list.
