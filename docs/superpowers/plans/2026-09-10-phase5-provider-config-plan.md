# Phase 5 Spec 3: Provider & AI Configuration — Implementation Plan

Design doc: `docs/superpowers/specs/2026-09-10-phase5-provider-config-design.md` — read it
first for the full rationale behind every decision below. This plan is the task breakdown;
it does not re-justify decisions the design doc already locked in.

Conventions this plan follows (all established by Specs 1/2, do not deviate):
- Each task ends with its own commit. Tests are written and run RED before the implementation
  (TDD), then GREEN after.
- `record_event(...)` is always followed by `db.commit()` in its own isolated try/except
  before any other pending session change (see `app/core/usage_tracking.py`'s docstring).
- Admin mutation routes: `require_role(UserRole.ADMIN)` + `require_csrf_header`, an `AuditLog`
  row on any actual change, `{"data": ..., "error": None}` response envelope.
- Frontend: server component pages use `serverGet`, mutating proxy routes use
  `proxyToBackend(..., {csrf: true})`, client components follow `AdminUsersTable.tsx`'s
  try/catch + destructive-toned error-banner pattern (NOT silent revert).

---

### Task 1: `ProviderSettings` model + migration 0010 + `get_or_create` helper

**Files:**
- Create: `app/models/provider_settings.py`
- Modify: `app/models/__init__.py`
- Create: `migrations/versions/0010_provider_settings.py`
- Create: `app/core/provider_settings.py`
- Create: `tests/test_provider_settings.py`

**Step 1: Write the failing tests** (`tests/test_provider_settings.py`)

```python
import uuid
from datetime import datetime

import pytest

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
```

Run: `python -m pytest tests/test_provider_settings.py -q` — expect `ModuleNotFoundError` /
collection errors (RED).

**Step 2: Create the model** (`app/models/provider_settings.py`)

```python
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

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
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
```

**Step 3: Register in `app/models/__init__.py`** — add
`from app.models.provider_settings import ProviderSettings` (alphabetical: after
`PasswordResetToken, RefreshToken` from `token.py`, before `Resume`) and add
`"ProviderSettings"` to `__all__` in the same alphabetical position.

**Step 4: Write the migration** (`migrations/versions/0010_provider_settings.py`)

Check `migrations/versions/0009_usage_events.py`'s `revision` value first — it must become
this migration's `down_revision`. Generate a new revision id the same way prior migrations
did (any unique lowercase-hex string not already used — check `migrations/versions/*.py` for
collisions). Table only, no seed-data insert (see design doc's rationale):

```python
"""add provider_settings table

Revision ID: <new>
Revises: f2c9d81a4b6e
Create Date: 2026-09-10 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '<new>'
down_revision: Union[str, None] = 'f2c9d81a4b6e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('provider_settings',
    sa.Column('id', sa.String(length=50), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('config', sa.JSON(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('updated_by_user_id', sa.String(length=36), nullable=True),
    sa.ForeignKeyConstraint(['updated_by_user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('provider_settings')
```

**Step 5: Write `get_or_create`** (`app/core/provider_settings.py`)

```python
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
```

**Step 6: Run tests, expect GREEN.** `python -m pytest tests/test_provider_settings.py -q`

**Step 7: Verify migration round-trips on SQLite**

```
cd backend && python -m alembic upgrade head && python -m alembic downgrade -1 && python -m alembic upgrade head
```
Expected: no errors (same check Spec 1/Phase 3's final reviews independently verified for
prior migrations — SQLite's limited `ALTER TABLE` support has broken a migration before,
e.g. `0007`'s `op.create_foreign_key` — this migration only does `create_table`/`drop_table`,
which SQLite handles natively, so this should be uneventful, but must still be run, not
assumed).

**Step 8: Commit**

```bash
git add app/models/provider_settings.py app/models/__init__.py migrations/versions/0010_provider_settings.py app/core/provider_settings.py tests/test_provider_settings.py
git commit -m "feat(backend): ProviderSettings model + migration 0010 + get_or_create helper"
```

---

### Task 2: Enable/config enforcement in `job_provider.py` and `llm_provider.py`

**Files:**
- Modify: `app/core/job_provider.py`
- Modify: `app/core/llm_provider.py`
- Modify: `tests/test_job_provider.py`
- Modify: `tests/test_llm_provider.py`

**Interfaces:** consumes `app/core/provider_settings.py`'s `get_or_create` (Task 1).

**Step 1: Write the failing tests**

Add to `tests/test_job_provider.py`:

```python
from app.core.job_provider import ProviderDisabledError, get_job_provider
from app.core.provider_settings import get_or_create


def test_get_job_provider_raises_when_disabled(db_session):
    row = get_or_create(db_session, "adzuna", "job")
    row.enabled = False
    db_session.commit()
    with pytest.raises(ProviderDisabledError):
        get_job_provider(db=db_session)


def test_get_job_provider_returns_provider_when_enabled(db_session):
    get_or_create(db_session, "adzuna", "job")
    db_session.commit()
    provider = get_job_provider(db=db_session)
    assert provider is not None


def test_get_job_provider_treats_missing_row_as_enabled(db_session):
    # No provider_settings row at all -- get_or_create inside get_job_provider
    # creates one with enabled=True as a side effect, so this must not raise.
    provider = get_job_provider(db=db_session)
    assert provider is not None
```

Note: `get_job_provider` currently has no `db` parameter and caches a module-level
singleton across the whole test session — check the existing
`test_get_job_provider_returns_singleton_adzuna_provider` test (line ~362) for how it resets
`app.core.job_provider._provider` via monkeypatch between tests; the new tests must do the
same (`monkeypatch.setattr("app.core.job_provider._provider", None)`) or they'll see a
provider cached from an earlier test and never actually exercise the enable-check.

Add to `tests/test_llm_provider.py`:

```python
import pytest

from app.core.llm_provider import AnthropicProvider


class _FailNTimesClient:
    """Fake AsyncAnthropic-shaped client -- only implements
    .messages.create(**kwargs), which is all AnthropicProvider.complete()
    calls on the real client. Raises RuntimeError the first `fail_count`
    calls, then returns a minimal real-shaped response."""

    def __init__(self, fail_count: int):
        self.fail_count = fail_count
        self.calls = 0
        self.messages = self

    async def create(self, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_count:
            raise RuntimeError("transient failure")
        return type("R", (), {"content": [type("C", (), {"text": "ok"})()]})()


@pytest.mark.asyncio
async def test_complete_retries_up_to_retry_count_then_succeeds():
    fake_client = _FailNTimesClient(fail_count=2)
    provider = AnthropicProvider(api_key="x", model="m", retry_count=2, client=fake_client)
    result = await provider.complete(system="s", user="u", max_tokens=10)
    assert result == "ok"
    assert fake_client.calls == 3  # 1 initial + 2 retries


@pytest.mark.asyncio
async def test_complete_raises_after_exhausting_retries():
    fake_client = _FailNTimesClient(fail_count=5)
    provider = AnthropicProvider(api_key="x", model="m", retry_count=2, client=fake_client)
    with pytest.raises(RuntimeError):
        await provider.complete(system="s", user="u", max_tokens=10)
    assert fake_client.calls == 3  # 1 initial + 2 retries, then gives up


@pytest.mark.asyncio
async def test_complete_clamps_max_tokens_to_cap():
    class _CapturingClient:
        def __init__(self):
            self.messages = self
            self.last_kwargs = None

        async def create(self, **kwargs):
            self.last_kwargs = kwargs
            return type("R", (), {"content": [type("C", (), {"text": "ok"})()]})()

    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", max_tokens_cap=50, client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=1000)
    assert fake_client.last_kwargs["max_tokens"] == 50


@pytest.mark.asyncio
async def test_complete_passes_temperature_when_set():
    class _CapturingClient:
        def __init__(self):
            self.messages = self
            self.last_kwargs = None

        async def create(self, **kwargs):
            self.last_kwargs = kwargs
            return type("R", (), {"content": [type("C", (), {"text": "ok"})()]})()

    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", temperature=0.3, client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert fake_client.last_kwargs["temperature"] == 0.3


@pytest.mark.asyncio
async def test_complete_omits_temperature_kwarg_when_unset():
    class _CapturingClient:
        def __init__(self):
            self.messages = self
            self.last_kwargs = None

        async def create(self, **kwargs):
            self.last_kwargs = kwargs
            return type("R", (), {"content": [type("C", (), {"text": "ok"})()]})()

    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert "temperature" not in fake_client.last_kwargs
```

Add analogous `get_llm_provider` disabled/enabled tests mirroring the job-provider ones
above (same shape, `"anthropic"`/`"llm"` instead of `"adzuna"`/`"job"`).

Run: expect failures (RED) — `ProviderDisabledError` doesn't exist yet,
`AnthropicProvider.__init__` doesn't accept `retry_count`/`max_tokens_cap`/`temperature`/
`client`.

**Step 2: Implement `job_provider.py` changes**

- Add `class ProviderDisabledError(Exception):` right after `JobProviderError`, with a
  docstring noting it's raised by `get_job_provider` (not `AdzunaProvider.search`) and must
  be caught wherever `JobProviderError` already is, so callers only need to add one more
  `except` clause (or catch both via a shared parent — simplest is `class
  ProviderDisabledError(JobProviderError):` so every existing `except JobProviderError` call
  site already catches it with zero changes; use this, it's the smaller diff).
- Change `get_job_provider`'s signature to `def get_job_provider(db: Session = Depends(get_db)) -> JobProvider:`
  (needs `from sqlalchemy.orm import Session` and `from app.database import get_db` added to
  imports). Body becomes:
  ```python
  def get_job_provider(db: Session = Depends(get_db)) -> JobProvider:
      row = get_or_create(db, "adzuna", "job")
      db.commit()
      if not row.enabled:
          raise ProviderDisabledError("Job search is currently disabled by an administrator")
      global _provider
      if _provider is None:
          _provider = AdzunaProvider(app_id=settings.ADZUNA_APP_ID or "", app_key=settings.ADZUNA_APP_KEY or "")
      return _provider
  ```
  (needs `from app.core.provider_settings import get_or_create` added). The
  `db.commit()` right after `get_or_create` is deliberate and isolated — it only ever
  persists a newly-self-healed row with no other pending change riding along, matching the
  "commit tracking-shaped writes immediately, in isolation" convention this repo has enforced
  everywhere else (`record_event`'s docstring, `_upsert_one`).

**Step 3: Implement `llm_provider.py` changes**

`AnthropicProvider.__init__` and `complete`:

```python
class AnthropicProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        temperature: float | None = None,
        max_tokens_cap: int | None = None,
        retry_count: int = 0,
        timeout_seconds: float | None = None,
        client: AsyncAnthropic | None = None,
    ):
        self._client = client or AsyncAnthropic(
            api_key=api_key, **({"timeout": timeout_seconds} if timeout_seconds is not None else {})
        )
        self._model = model
        self._temperature = temperature
        self._max_tokens_cap = max_tokens_cap
        self._retry_count = retry_count

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        effective_max_tokens = (
            min(max_tokens, self._max_tokens_cap) if self._max_tokens_cap is not None else max_tokens
        )
        kwargs: dict = {
            "model": self._model,
            "max_tokens": effective_max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature

        last_exc: Exception | None = None
        for attempt in range(self._retry_count + 1):
            try:
                response = await self._client.messages.create(**kwargs)
                return response.content[0].text
            except Exception as exc:  # noqa: BLE001 -- re-raised verbatim after retries exhausted
                last_exc = exc
        assert last_exc is not None
        raise last_exc
```

(`client` param mirrors `AdzunaProvider.search`'s existing `http_client` injection point —
same dependency-injection-for-testability convention, not a new pattern.)

`get_llm_provider` — same enable-check shape as `get_job_provider`, plus config application
and a rebuild-on-config-change check:

```python
_provider: LLMProvider | None = None
_provider_config_updated_at: datetime | None = None


def get_llm_provider(db: Session = Depends(get_db)) -> LLMProvider:
    row = get_or_create(db, "anthropic", "llm")
    db.commit()
    if not row.enabled:
        raise ProviderDisabledError("AI features are currently disabled by an administrator")

    global _provider, _provider_config_updated_at
    if _provider is None or row.updated_at != _provider_config_updated_at:
        config = row.config or {}
        _provider = AnthropicProvider(
            api_key=settings.ANTHROPIC_API_KEY or "",
            model=config.get("model") or settings.ANTHROPIC_MODEL,
            temperature=config.get("temperature"),
            max_tokens_cap=config.get("max_tokens_cap"),
            retry_count=config.get("retry_count") or 0,
            timeout_seconds=config.get("timeout_seconds"),
        )
        _provider_config_updated_at = row.updated_at
    return _provider
```

Needs new import: `class ProviderDisabledError(JobProviderError)` lives in `job_provider.py`
per Step 2 above — `llm_provider.py` needs its own, since `LLMProvider`/`JobProvider` are
unrelated hierarchies. Define `class ProviderDisabledError(Exception):` locally in
`llm_provider.py` too (duplicated name across two modules, deliberately — matches the
existing `JobProviderError`/no-equivalent-LLM-error-class asymmetry already in this repo;
each module's errors are self-contained, nothing imports one module's error class from the
other). Add `from datetime import datetime`, `from sqlalchemy.orm import Session`,
`from app.database import get_db`, `from app.core.provider_settings import get_or_create`.

**Step 4: Run full test files, expect GREEN.**
`python -m pytest tests/test_job_provider.py tests/test_llm_provider.py -q`

**Step 5: Commit**

```bash
git add app/core/job_provider.py app/core/llm_provider.py tests/test_job_provider.py tests/test_llm_provider.py
git commit -m "feat(backend): DB-backed enable/disable + AI settings enforcement in job/llm providers"
```

---

### Task 3: Wire `ProviderDisabledError` into the routes that call these providers

**SUPERSEDED during execution** — Task 2's review found that `ProviderDisabledError` is
raised from inside a FastAPI `Depends()` resolution, which runs before a route's function
body (and its own try/except) ever executes, so no route-level catch here could ever have
worked as originally planned. Fixed instead, in Task 2's own fix-round commit, with: a single
shared `ProviderDisabledError` (`app/core/provider_settings.py`) plus one
`@app.exception_handler(ProviderDisabledError)` in `main.py` that converts it to a clean 503
regardless of which dependency raised it (no per-route wiring needed), and lazy resolution
(`get_llm_provider(db)` called directly, not via an eager route-level `Depends()`) in
`match_job`/`analyze_job_description_route` specifically, so a disabled LLM provider doesn't
503 a request that never needed it (an already-analyzed job/JD, non-force). See
`.superpowers/sdd/progress.md`'s Task 2 entry for the full rationale. The section below is
kept for historical record only — do not execute it.

<details>
<summary>Original Task 3 text (not executed)</summary>


**Files:**
- Modify: `app/api/jobs.py`
- Modify: `app/api/job_descriptions.py`
- Modify: `tests/test_jobs_search_route.py`
- Modify: `tests/test_job_description_analyze_route.py`
- Modify: `tests/test_job_description_tailor_route.py`

**Interfaces:** `ProviderDisabledError` (Task 2, subclasses `JobProviderError` for the job
side; a standalone class in `llm_provider.py` for the LLM side — check both routes' current
`except` clauses before assuming one catch-all works for both).

**Step 1: Write the failing tests**

`jobs.py`'s search route already does `except JobProviderError as exc:` — since
`job_provider.ProviderDisabledError` subclasses it, **no route-level change is needed there**
for the exception to be caught; only its resulting status code might need adjusting per the
design doc (503, not whatever `JobProviderError` currently maps to — check the existing
`except JobProviderError` block's status code first). Add a test overriding
`get_job_provider` to raise `ProviderDisabledError` directly (bypassing DB — simplest,
consistent with how `FakeJobProvider`-based tests already fully replace the dependency) and
asserting the route returns 503 with a clean error body, not a 500.

`job_descriptions.py`'s analyze/tailor routes: check what they currently catch around
`llm.complete(...)` calls — if there's no existing `except` wrapping LLM failures into a
clean response, add one for `llm_provider.ProviderDisabledError` specifically (do not
broaden to bare `Exception` — match the specificity of the job-provider precedent). Add
equivalent 503 tests to `test_job_description_analyze_route.py` and
`test_job_description_tailor_route.py`.

**Step 2: Implement.** Read the actual current exception-handling shape in both route files
before writing this — do not assume; match whatever pattern `jobs.py`'s search route already
established (log line, `record_event(success=False, ...)` if applicable, HTTPException with
a clean `detail`).

**Step 3: Run affected test files, expect GREEN.**

**Step 4: Commit**

```bash
git add app/api/jobs.py app/api/job_descriptions.py tests/test_jobs_search_route.py tests/test_job_description_analyze_route.py tests/test_job_description_tailor_route.py
git commit -m "feat(backend): 503 response when an admin has disabled the job/LLM provider"
```

</details>

---

### Task 4: `admin_providers.py` — `GET /api/admin/providers`

**Files:**
- Create: `app/schemas/provider.py`
- Create: `app/api/admin_providers.py`
- Modify: `app/main.py`
- Create: `tests/test_admin_providers_api.py`

**Interfaces:** `ProviderSettings`/`get_or_create` (Task 1), `UsageEvent` (existing,
`app/models/usage_event.py`), `require_role`/`require_csrf_header` (existing,
`app/core/deps.py`).

**Step 1: Write the failing tests** (`tests/test_admin_providers_api.py`) — follow
`tests/test_admin_api.py`'s exact fixture shape (own tiny `FastAPI()` app, `admin`/`regular`
users, `client.cookies.set("access_token", create_access_token(admin.id))`). Cover:

- `test_regular_user_forbidden` — 403.
- `test_admin_lists_both_providers` — seeds nothing (relies on `get_or_create` self-heal via
  the route itself), asserts response has exactly `{"adzuna", "anthropic"}` as ids.
- `test_list_reflects_disabled_flag` — pre-seed `ProviderSettings(id="adzuna", kind="job",
  enabled=False)`, asserts that row's `"enabled": false` in the response.
- `test_list_connected_reflects_env_credentials` — monkeypatch `app.config.settings.ADZUNA_APP_ID`
  to `""`/`None`, asserts `"connected": false` for `adzuna` (and `true` when both env vars
  set — use `monkeypatch.setattr` on the imported `settings` object, matching how other tests
  in this repo already monkeypatch `settings.*`, e.g. `test_job_provider.py`'s singleton
  test).
- `test_list_includes_24h_request_and_error_counts` — insert `UsageEvent` rows via
  `db_session` directly: 2 `provider="adzuna", event_type="job_search", success=True`, 1
  `success=False`, and one more with `created_at` set to 25 hours ago (outside the window) —
  assert `request_count_24h == 2` (the old + the 1 failure both count toward *request* count
  if that's the design — re-check design doc: "request_count_24h" is total requests
  regardless of success, "error_count_24h" is the failure subset; the 25h-old row must be
  excluded from both).
- `test_list_last_success_and_last_error_are_unbounded_by_time_window` — a success row 48h
  old (outside the 24h window) still populates `last_success_at`; a failure row's `meta.error`
  populates `last_error`.
- `test_list_anthropic_config_shows_effective_model_default` — no config set, asserts
  `config.model == settings.ANTHROPIC_MODEL` (the fallback, not `null`).

Run: expect `ModuleNotFoundError` (RED).

**Step 2: Implement `app/schemas/provider.py`**

```python
from pydantic import BaseModel


class ProviderStats(BaseModel):
    id: str
    kind: str
    enabled: bool
    connected: bool
    config: dict | None
    request_count_24h: int
    error_count_24h: int
    last_success_at: str | None
    last_error: str | None
    last_error_at: str | None
```

(A plain response-shaping schema, not a request body — used for documentation/typing, the
route hand-builds the dict per the existing `_user_row`-style convention rather than
`.model_dump()`-ing a constructed instance, matching `admin.py`'s `_user_row` precedent.)

**Step 3: Implement `app/api/admin_providers.py`**

```python
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import require_role
from app.core.provider_settings import get_or_create
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.provider_settings import ProviderSettings
from app.models.usage_event import UsageEvent
from app.models.user import UserRole

router = APIRouter()

_PROVIDERS = [("adzuna", "job"), ("anthropic", "llm")]


def _connected(provider_id: str) -> bool:
    if provider_id == "adzuna":
        return bool(settings.ADZUNA_APP_ID) and bool(settings.ADZUNA_APP_KEY)
    if provider_id == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY)
    return False


def _effective_config(row: ProviderSettings) -> dict | None:
    if row.kind != "llm":
        return None
    config = dict(row.config or {})
    config["model"] = config.get("model") or settings.ANTHROPIC_MODEL
    return config


def _provider_row(db: Session, row: ProviderSettings) -> dict:
    since = utcnow() - timedelta(hours=24)
    window_events = select(UsageEvent).where(UsageEvent.provider == row.id, UsageEvent.created_at >= since)
    request_count = db.scalar(select(func.count()).select_from(window_events.subquery()))
    error_count = db.scalar(
        select(func.count()).select_from(window_events.where(UsageEvent.success.is_(False)).subquery())
    )
    last_success = db.scalar(
        select(UsageEvent)
        .where(UsageEvent.provider == row.id, UsageEvent.success.is_(True))
        .order_by(UsageEvent.created_at.desc())
        .limit(1)
    )
    last_error = db.scalar(
        select(UsageEvent)
        .where(UsageEvent.provider == row.id, UsageEvent.success.is_(False))
        .order_by(UsageEvent.created_at.desc())
        .limit(1)
    )
    return {
        "id": row.id,
        "kind": row.kind,
        "enabled": row.enabled,
        "connected": _connected(row.id),
        "config": _effective_config(row),
        "request_count_24h": request_count or 0,
        "error_count_24h": error_count or 0,
        "last_success_at": last_success.created_at.isoformat() if last_success else None,
        "last_error": (last_error.meta or {}).get("error") if last_error else None,
        "last_error_at": last_error.created_at.isoformat() if last_error else None,
    }


@router.get("", dependencies=[Depends(require_role(UserRole.ADMIN))])
def list_providers(db: Session = Depends(get_db)):
    rows = [get_or_create(db, pid, kind) for pid, kind in _PROVIDERS]
    db.commit()
    return {"data": [_provider_row(db, row) for row in rows], "error": None}
```

Double-check `select(...).subquery()` + `func.count()` is a pattern already used elsewhere in
this codebase (`job_dedup.py`'s `count_sources` is the most likely precedent) — match its
exact style rather than inventing a new one if a cleaner idiom already exists there.

**Step 4: Wire the router into `main.py`** — add
`from app.api import admin, admin_providers, auth, ...` (alphabetical insert) and
`app.include_router(admin_providers.router, prefix="/api/admin/providers", tags=["admin"])`
placed near the existing `admin.router` include. Note the prefix is `/api/admin/providers`,
not `/api/admin` — unlike `admin.py`'s routes (which declare `/users` under a shared
`/api/admin` prefix), this router's `list_providers` is declared at `""` so it resolves to
exactly `GET /api/admin/providers` with no path segment collision risk against `admin.py`'s
`/users` routes.

**Step 5: Run tests, expect GREEN.** `python -m pytest tests/test_admin_providers_api.py -q`

**Step 6: Commit**

```bash
git add app/schemas/provider.py app/api/admin_providers.py app/main.py tests/test_admin_providers_api.py
git commit -m "feat(backend): GET /api/admin/providers with 24h stats + effective config"
```

---

### Task 5: `PATCH /api/admin/providers/{id}`

**Files:**
- Modify: `app/schemas/provider.py`
- Modify: `app/api/admin_providers.py`
- Modify: `tests/test_admin_providers_api.py`

**Step 1: Write the failing tests**

- `test_patch_enables_and_disables` — PATCH `{"enabled": false}`, assert response +
  a follow-up GET both show `false`; PATCH `{"enabled": true}` flips it back.
- `test_patch_unknown_id_404s`.
- `test_patch_requires_csrf_header` — omit the CSRF header, assert 403 (mirrors every other
  mutating admin route's test).
- `test_patch_requires_at_least_one_field` — empty body, assert 422.
- `test_patch_anthropic_config_fields` — PATCH `{"model": "claude-x", "temperature": 0.5,
  "max_tokens_cap": 100, "retry_count": 2, "timeout_seconds": 5.0}`, assert all five land in
  `config` on a follow-up GET.
- `test_patch_adzuna_ignores_config_fields` — PATCH `{"enabled": false, "model": "ignored"}`
  on `adzuna`, assert 200 (not 422) and the response has no `model` key change (adzuna's
  `config` stays `null`/absent) — proves the design doc's "silently ignored, not a 422" rule.
- `test_patch_writes_audit_log` — assert an `AuditLog` row with
  `action="admin_provider_update", target_type="provider", target_id="anthropic"` exists
  after a config-changing PATCH, with `meta` containing the changed field names.
- `test_patch_sets_updated_by_user_id` — assert the row's `updated_by_user_id` equals the
  acting admin's id after a PATCH.

**Step 2: Implement.** Extend `app/schemas/provider.py`:

```python
class AdminProviderUpdate(BaseModel):
    enabled: bool | None = None
    model: str | None = None
    temperature: float | None = None
    max_tokens_cap: int | None = None
    retry_count: int | None = None
    timeout_seconds: float | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self):
        if all(
            v is None
            for v in (self.enabled, self.model, self.temperature, self.max_tokens_cap, self.retry_count, self.timeout_seconds)
        ):
            raise ValueError("At least one field must be provided")
        return self
```

(same `@model_validator` pattern as `AdminUserUpdate` in `app/schemas/admin.py` — import
`model_validator` from `pydantic`.)

Add to `app/api/admin_providers.py`:

```python
_CONFIG_FIELDS = ("model", "temperature", "max_tokens_cap", "retry_count", "timeout_seconds")


@router.patch(
    "/{provider_id}",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
def update_provider(
    provider_id: str,
    payload: AdminProviderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = next((kind for pid, kind in _PROVIDERS if pid == provider_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    row = get_or_create(db, provider_id, match)

    changes: dict[str, dict[str, object]] = {}
    if payload.enabled is not None and payload.enabled != row.enabled:
        changes["enabled"] = {"from": row.enabled, "to": payload.enabled}
        row.enabled = payload.enabled

    if row.kind == "llm":
        config = dict(row.config or {})
        for field in _CONFIG_FIELDS:
            value = getattr(payload, field)
            if value is not None and config.get(field) != value:
                changes[field] = {"from": config.get(field), "to": value}
                config[field] = value
        if any(f in changes for f in _CONFIG_FIELDS):
            row.config = config

    row.updated_by_user_id = current_user.id
    if changes:
        db.add(
            AuditLog(
                user_id=current_user.id, action="admin_provider_update", target_type="provider",
                target_id=provider_id, meta=changes,
            )
        )
    db.commit()
    return {"data": _provider_row(db, row), "error": None}
```

Needs new imports in `admin_providers.py`: `HTTPException`, `status` from `fastapi`;
`require_csrf_header`, `get_current_user` from `app.core.deps`; `User` from
`app.models.user`; `AuditLog` from `app.models.audit`; `AdminProviderUpdate` from
`app.schemas.provider`.

Note `row.updated_by_user_id = current_user.id` is set unconditionally (even for a
config-only PATCH that changes nothing, e.g. re-PATCHing the same value) — mirrors
`update_user`'s existing no-op-is-still-200 behavior, but re-check `update_user` for whether
it writes an `AuditLog` row on a true no-op (it doesn't — `if changes:` guards that) and
match that exactly; only `updated_by_user_id`/`updated_at` (via the model's `onupdate`)
should touch on a no-op PATCH, no audit row.

**Step 3: Run tests, expect GREEN.**

**Step 4: Commit**

```bash
git add app/schemas/provider.py app/api/admin_providers.py tests/test_admin_providers_api.py
git commit -m "feat(backend): PATCH /api/admin/providers/{id} for enable/disable + AI settings"
```

---

### Task 6: `POST /api/admin/providers/{id}/test`

**Files:**
- Modify: `app/api/admin_providers.py`
- Modify: `tests/test_admin_providers_api.py`
- Modify: `app/models/usage_event.py` (docstring only — new `event_type` value)

**Interfaces:** `get_job_provider`/`get_llm_provider` (Task 2) — but the test endpoint must
bypass the `enabled` check (design doc: "an admin must be able to test a disabled provider").
Do NOT call `get_job_provider(db)`/`get_llm_provider(db)` as FastAPI dependencies here for
that reason — construct the provider directly the same way those functions do internally
(duplicated 2-3 lines, deliberately, rather than adding an `ignore_enabled` flag to the real
dependency that production code could accidentally pass).

**Step 1: Write the failing tests** — use `app.dependency_overrides` to replace
`get_job_provider`/`get_llm_provider` is not applicable here since the route constructs
providers directly (see above); instead monkeypatch `AdzunaProvider.search`/
`AnthropicProvider.complete` at the class level for the test (`monkeypatch.setattr
(AdzunaProvider, "search", fake_search)`), matching a pattern check first in
`test_job_provider.py`/`test_llm_provider.py` for how class-level monkeypatching is already
done elsewhere in this repo, if at all — otherwise use `unittest.mock.AsyncMock`.

- `test_test_endpoint_success_returns_latency` — mock the provider call to succeed instantly,
  assert `{"success": true, "latency_ms": <int>, "error": null}`.
- `test_test_endpoint_failure_returns_error_not_500` — mock the provider call to raise
  `JobProviderError("boom")`, assert HTTP 200 (not 500) with `{"success": false, "error":
  "boom", ...}` — per design doc, provider failure is reported in the body, not as an HTTP
  error.
- `test_test_endpoint_works_when_provider_disabled` — pre-seed `enabled=False`, assert the
  test call still executes (200, not 503).
- `test_test_endpoint_records_usage_event` — assert a `UsageEvent(event_type="provider_test",
  provider=<id>, success=...)` row exists after the call.
- `test_test_endpoint_unknown_id_404s`.

**Step 2: Implement.**

```python
import time

from app.core.job_provider import AdzunaProvider, JobProviderError
from app.core.llm_provider import AnthropicProvider
from app.core.usage_tracking import record_event
from app.schemas.job import JobSearchParams


@router.post(
    "/{provider_id}/test",
    dependencies=[Depends(require_role(UserRole.ADMIN)), Depends(require_csrf_header)],
)
async def test_provider(
    provider_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    match = next((kind for pid, kind in _PROVIDERS if pid == provider_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")

    row = get_or_create(db, provider_id, match)
    start = time.monotonic()
    error: str | None = None
    try:
        if provider_id == "adzuna":
            provider = AdzunaProvider(app_id=settings.ADZUNA_APP_ID or "", app_key=settings.ADZUNA_APP_KEY or "")
            await provider.search(JobSearchParams(keywords="test", results_per_page=1, country="gb", page=1))
        else:
            config = row.config or {}
            provider = AnthropicProvider(
                api_key=settings.ANTHROPIC_API_KEY or "",
                model=config.get("model") or settings.ANTHROPIC_MODEL,
                temperature=config.get("temperature"),
                max_tokens_cap=config.get("max_tokens_cap"),
                retry_count=config.get("retry_count") or 0,
                timeout_seconds=config.get("timeout_seconds"),
            )
            await provider.complete(system="Reply with one word.", user="Say hi.", max_tokens=8)
    except (JobProviderError, Exception) as exc:  # noqa: BLE001 -- this endpoint's whole
        # purpose is to report ANY provider-call failure in the body, not propagate it
        error = str(exc)[:500]
    latency_ms = int((time.monotonic() - start) * 1000)

    try:
        record_event(
            db, user_id=current_user.id, event_type="provider_test", provider=provider_id,
            success=error is None, meta={"latency_ms": latency_ms, "error": error},
        )
        db.commit()
    except Exception:
        db.rollback()

    return {"data": {"success": error is None, "latency_ms": latency_ms, "error": error}, "error": None}
```

Check `JobSearchParams`' actual required fields in `app/schemas/job.py` before writing the
literal call above — the example may be missing a required field or use a wrong default;
match the real schema, not this sketch.

**Step 3: Update `app/models/usage_event.py`'s docstring/comment** — the `event_type` inline
comment (`# "llm_request" | "job_search" | "job_export"`) gains `| "provider_test"`.

**Step 4: Run tests, expect GREEN.**

**Step 5: Commit**

```bash
git add app/api/admin_providers.py tests/test_admin_providers_api.py app/models/usage_event.py
git commit -m "feat(backend): POST /api/admin/providers/{id}/test"
```

---

### Task 7: Full backend-suite verification

**Files:** none (verification only).

- [ ] Run `python -m pytest -q` from `backend/` — expect all pass (baseline was 454 passed/2
      skipped before this spec; should now be higher, no regressions).
- [ ] `python -m alembic upgrade head` from a clean throwaway DB (or re-verify the round-trip
      from Task 1 once more now other migrations exist after it, if any land later — at this
      point 0010 is still head).
- [ ] Commit nothing (verification-only) — if anything fails, fix forward in a new commit.

---

### Task 8: Frontend types + proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts`
- Create: `frontend/src/app/api/admin/providers/route.ts`
- Create: `frontend/src/app/api/admin/providers/[id]/route.ts`
- Create: `frontend/src/app/api/admin/providers/[id]/test/route.ts`

**Step 1: Add types** to `frontend/src/lib/types.ts` (near the existing `AdminUserRow`,
added in Spec 2 Task 7 — match its exact placement convention):

```ts
export type ProviderConfig = {
  model: string;
  temperature: number | null;
  max_tokens_cap: number | null;
  retry_count: number | null;
  timeout_seconds: number | null;
};

export type ProviderRow = {
  id: string;
  kind: "job" | "llm";
  enabled: boolean;
  connected: boolean;
  config: ProviderConfig | null;
  request_count_24h: number;
  error_count_24h: number;
  last_success_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
};

export type ProviderTestResult = {
  success: boolean;
  latency_ms: number;
  error: string | null;
};
```

**Step 2: Proxy routes** — verbatim copy of `frontend/src/app/api/admin/users/[id]/route.ts`'s
shape (`proxyToBackend`, `{csrf: true}` on mutations):

`frontend/src/app/api/admin/providers/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/admin/providers", request);
}
```

`frontend/src/app/api/admin/providers/[id]/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function PATCH(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/admin/providers/${id}`, request, { csrf: true });
}
```

`frontend/src/app/api/admin/providers/[id]/test/route.ts`:
```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/admin/providers/${id}/test`, request, { csrf: true });
}
```

Check `proxyToBackend`'s actual signature in `frontend/src/lib/proxy.ts` first (whether GET
needs `{csrf: true}` too or only mutations, matching the existing users proxy route's
asymmetry) before assuming the above is exactly right.

**Step 3: Typecheck.** `npx tsc --noEmit` — expect no errors (nothing consumes these types
yet, but they must at least compile standalone).

**Step 4: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/app/api/admin/providers
git commit -m "feat(frontend): provider types + admin providers proxy routes"
```

---

### Task 9: Admin section tabs (`AdminNav`) + `ProviderCard`

**Files:**
- Create: `frontend/src/components/admin/AdminNav.tsx`
- Modify: `frontend/src/app/admin/page.tsx` (add `<AdminNav />`)
- Create: `frontend/src/components/admin/ProviderCard.tsx`

**Interfaces:** consumes `ProviderRow`/`ProviderTestResult` (Task 8).

**Step 1: `AdminNav`** — a small client component, two links (`/admin` "Users",
`/admin/providers` "Providers"), active-state styling matching `Sidebar.tsx`'s
`usePathname()`-based active-link pattern (reuse that same visual language — underline or
`bg-primary/10 text-primary` treatment — not a new one):

```tsx
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const TABS = [
  { label: "Users", href: "/admin" },
  { label: "Providers", href: "/admin/providers" },
];

export function AdminNav() {
  const pathname = usePathname();
  return (
    <nav className="mb-8 flex gap-1 border-b border-border/60">
      {TABS.map((tab) => (
        <Link
          key={tab.href}
          href={tab.href}
          className={cn(
            "border-b-2 border-transparent px-3 py-2 text-sm text-muted-foreground transition-colors hover:text-foreground",
            pathname === tab.href && "border-primary font-medium text-foreground"
          )}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}
```

Add `<AdminNav />` to `frontend/src/app/admin/page.tsx` right after the `<h1>`/`<p>` intro
block, before `<AdminUserFilters .../>`.

**Step 2: `ProviderCard`** — one card per provider row. Follow `AdminUsersTable.tsx`'s
mutation pattern exactly (local `useState` for the row, `pending`/`error` state per action,
try/catch around `fetch`, parse the real `{data, error: {message}}` envelope on failure, show
a destructive-toned error banner — NOT a silent revert, since this spec's own review of Spec
2 already flagged that exact defect once):

```tsx
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { ProviderRow, ProviderTestResult } from "@/lib/types";

export function ProviderCard({ initial }: { initial: ProviderRow }) {
  const [provider, setProvider] = useState(initial);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [testing, setTesting] = useState(false);

  async function patch(body: Record<string, unknown>) {
    setPending(true);
    setError(null);
    try {
      const res = await fetch(`/api/admin/providers/${provider.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-Requested-With": "career-intel-frontend" },
        body: JSON.stringify(body),
      });
      const json = await res.json();
      if (!res.ok) {
        setError(json?.error?.message ?? "Update failed");
        return;
      }
      setProvider(json.data);
    } catch {
      setError("Network error — update may not have been saved");
    } finally {
      setPending(false);
    }
  }

  async function runTest() {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await fetch(`/api/admin/providers/${provider.id}/test`, {
        method: "POST",
        headers: { "X-Requested-With": "career-intel-frontend" },
      });
      const json = await res.json();
      setTestResult(json.data);
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="rounded-lg border border-border/60 p-5">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="font-medium capitalize">{provider.id}</h3>
          <span
            className={cn(
              "text-xs",
              provider.connected ? "text-emerald-600" : "text-muted-foreground"
            )}
          >
            {provider.connected ? "Connected" : "Not configured"}
          </span>
        </div>
        <Button size="sm" variant={provider.enabled ? "outline" : "default"} disabled={pending} onClick={() => patch({ enabled: !provider.enabled })}>
          {provider.enabled ? "Disable" : "Enable"}
        </Button>
      </div>
      {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
      <dl className="mt-4 grid grid-cols-2 gap-2 text-sm text-muted-foreground">
        <div>Requests (24h): {provider.request_count_24h}</div>
        <div>Errors (24h): {provider.error_count_24h}</div>
        <div>Last success: {provider.last_success_at ?? "Never"}</div>
        <div>Last error: {provider.last_error ?? "None"}</div>
      </dl>
      {provider.kind === "llm" && provider.config && (
        <ProviderConfigForm config={provider.config} pending={pending} onSave={(fields) => patch(fields)} />
      )}
      <div className="mt-4 flex items-center gap-2">
        <Button size="sm" variant="outline" disabled={testing} onClick={runTest}>
          {testing ? "Testing..." : "Test"}
        </Button>
        {testResult && (
          <span className={testResult.success ? "text-emerald-600" : "text-destructive"}>
            {testResult.success ? `OK (${testResult.latency_ms}ms)` : testResult.error}
          </span>
        )}
      </div>
    </div>
  );
}
```

`cn` needs importing from `@/lib/utils`. `ProviderConfigForm` is a small inline sub-component
(same file, not exported) — five labeled number/text inputs (model, temperature,
max_tokens_cap, retry_count, timeout_seconds) seeded from `config`, local `useState`, one
Save button calling `onSave` with only the changed fields. Keep it simple — this is an admin
settings form, not a polished end-user surface; follow `AdminUserFilters.tsx`'s plain
`<select>`/`<input>` + inline Tailwind classes style, no new form library.

**Step 3: Typecheck.** `npx tsc --noEmit`.

**Step 4: Commit**

```bash
git add frontend/src/components/admin/AdminNav.tsx frontend/src/components/admin/ProviderCard.tsx frontend/src/app/admin/page.tsx
git commit -m "feat(frontend): AdminNav tabs + ProviderCard"
```

---

### Task 10: `/admin/providers` page

**Files:**
- Create: `frontend/src/app/admin/providers/page.tsx`

**Step 1: Write the page** — server component, same `serverGet` pattern as `/admin/page.tsx`:

```tsx
import { AdminNav } from "@/components/admin/AdminNav";
import { ProviderCard } from "@/components/admin/ProviderCard";
import { serverGet } from "@/lib/api";
import type { ProviderRow } from "@/lib/types";

export default async function AdminProvidersPage() {
  const { body } = await serverGet<ProviderRow[]>("/api/admin/providers");
  const providers = body.data ?? [];

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Providers</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Enable, disable, and configure the job search and AI providers.
      </p>
      <AdminNav />
      <div className="grid gap-4 sm:grid-cols-2">
        {providers.map((p) => (
          <ProviderCard key={p.id} initial={p} />
        ))}
      </div>
    </main>
  );
}
```

`admin/layout.tsx` already gates the whole `/admin/*` subtree on `role === "ADMIN"` — no
additional auth check needed in this page (matches `/admin/page.tsx`'s precedent of trusting
the layout).

**Step 2: Full frontend verification.** `npm test && npx tsc --noEmit && npm run build`.

**Step 3: Manual smoke-check note** (checklist for whoever runs both servers — same
disclaimer Spec 2's Task 9 used, no browser automation available in this environment): log in
as ADMIN, visit `/admin/providers`, toggle Adzuna off/on, edit Anthropic's temperature and
save, click Test on both cards, confirm results render without a page reload.

**Step 4: Commit**

```bash
git add frontend/src/app/admin/providers/page.tsx
git commit -m "feat(frontend): wire /admin/providers page"
```

---

### Task 11: Full-suite verification (final)

Same as Task 7 but after the frontend tasks too:
- [ ] `python -m pytest -q` (backend) — no regressions from Task 7's count.
- [ ] `npm test && npx tsc --noEmit && npm run build` (frontend) — all clean.
- [ ] Commit nothing — fix forward if anything fails.

After Task 11, dispatch the same two-stage review this session has used for every prior
spec/task in this project: a per-task-8/9/10 diff review is optional given their small size,
but a **final whole-branch review** covering the full commit range for this spec (first
commit of Task 1 through the last commit of Task 10) is required before merge, same as Specs
1/2. Update `.superpowers/sdd/progress.md` with each task's outcome as it completes, matching
the existing log format exactly.
