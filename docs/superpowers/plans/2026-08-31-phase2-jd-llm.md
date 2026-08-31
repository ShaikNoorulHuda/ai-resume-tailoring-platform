# Phase 2 Spec 2 (JD Input & LLMProvider Abstraction) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the `LLMProvider` abstraction (Anthropic-backed, proven by a real skip-if-no-key integration test) and a standalone Job Description feature (paste-or-URL save, list, view, delete — no LLM analysis yet).

**Architecture:** Backend: `LLMProvider` ABC + `AnthropicProvider` (mirrors Spec 1's `StorageProvider`/`LocalStorage` pattern exactly — FastAPI dependency for testability). A separate, SSRF-guarded `fetch_and_extract_text()` utility powers the URL-input path. A new `JobDescription` model (one-to-many per user, unlike the resume's one-to-one) with standard create/list/detail/delete routes. Frontend: a `/job-descriptions` list+add page and a `/job-descriptions/[id]` detail page, wired into the Sidebar.

**Tech Stack:** FastAPI + SQLAlchemy/Alembic (backend, unchanged from Spec 1), Next.js App Router + Tailwind + shadcn (frontend, unchanged), `anthropic` SDK, `httpx` (already a dependency), `beautifulsoup4` for HTML text extraction.

## Global Constraints

- `LLMProvider` is an ABC with exactly one method for this spec: `async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str`. No structured/JSON-mode helpers yet — nothing consumes them this spec (YAGNI); Spec 3/4 extends this when they have a real need.
- `AnthropicProvider` is the only concrete implementation. API key and model come from `Settings` (`ANTHROPIC_API_KEY: str | None`, `ANTHROPIC_MODEL: str = "claude-haiku-4-5-20251001"`), never hardcoded.
- The LLM integration test is real (no mocking the Anthropic API) but must skip — not fail — when `ANTHROPIC_API_KEY` is unset, via `@pytest.mark.skipif`.
- `JobDescription` is one-to-many per user (`user_id` is a plain FK, NOT unique) — multiple saved JDs per user, unlike the resume's replace-on-upload model.
- Every route derives rows from `current_user.id` — filtered directly in the query (`.where(JobDescription.id == ..., JobDescription.user_id == ...)`), never a bare client-supplied id lookup followed by a separate ownership check.
- CSRF (`X-Requested-With: career-intel-frontend`) required on POST/DELETE, matching every existing mutating endpoint. GET routes correctly omit it.
- Response envelope: `{"data": ..., "error": ...}`; error paths `raise HTTPException(...)`, never a hand-rolled envelope.
- `raw_text` capped at 50,000 characters (`MAX_RAW_TEXT_LENGTH`) on both the paste and URL-fetch paths — reject oversized with 400.
- URL fetch is SSRF-guarded: only `http`/`https` schemes; resolve the hostname and reject any resolved address that isn't `ipaddress.IPv4Address/IPv6Address.is_global`; re-validate the final URL's host after following redirects (max 3); cap the read response at 2MB before the 50k-char text cap even applies.
- Postgres-portable schema: `String(n)` with explicit lengths, UUIDs as `String(36)`, no native `ARRAY`/`JSONB` (none needed here — `raw_text` is plain `Text`).
- `GET /api/job-descriptions` returns summary fields only (`id`, `title`, `source`, `created_at`) — never the full `raw_text` in the list payload.
- No PUT/edit route — re-save as a new entry or delete.

---

## Task List Overview

1. Dependencies + config + `LLMProvider`/`AnthropicProvider` + skip-if-no-key integration test
2. SSRF-guarded URL fetch + text extraction (`url_fetch.py`)
3. `JobDescription` model + migration + `User.job_descriptions` relationship
4. `JobDescriptionCreate` schema (mutual-exclusivity validation)
5. `POST /api/job-descriptions`
6. `GET /api/job-descriptions` (list) + `GET /api/job-descriptions/{id}` (detail) + `DELETE /api/job-descriptions/{id}`
7. Wire `job_descriptions` router into `main.py`
8. Frontend: types + proxy routes
9. Frontend: `JobDescriptionForm` component
10. Frontend: `/job-descriptions` list page
11. Frontend: `/job-descriptions/[id]` detail page
12. Frontend: Sidebar nav wiring

---

### Task 1: Dependencies + config + `LLMProvider`/`AnthropicProvider`

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/app/config.py`
- Create: `backend/app/core/llm_provider.py`
- Test: `backend/tests/test_llm_provider.py`

**Interfaces:**
- Consumes: `Settings` (existing, `backend/app/config.py`).
- Produces: `LLMProvider` (ABC), `AnthropicProvider`, `get_llm_provider() -> LLMProvider` (FastAPI dependency) — Spec 3/4 will `Depends(get_llm_provider)`.

- [ ] **Step 1: Add the `anthropic` dependency**

Append to `backend/requirements.txt`:
```
anthropic==0.40.0
beautifulsoup4==4.12.3
```

Run: `pip install -r requirements.txt` (from `backend/`).

- [ ] **Step 2: Add config fields**

In `backend/app/config.py`, add two fields to the `Settings` class (after `ENV: str = "development"`):

```python
    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-haiku-4-5-20251001"
```

- [ ] **Step 3: Write the failing test**

```python
# backend/tests/test_llm_provider.py
import pytest

from app.config import settings
from app.core.llm_provider import AnthropicProvider


@pytest.mark.skipif(not settings.ANTHROPIC_API_KEY, reason="ANTHROPIC_API_KEY not set — skipping live API test")
@pytest.mark.asyncio
async def test_anthropic_provider_returns_real_completion():
    provider = AnthropicProvider(api_key=settings.ANTHROPIC_API_KEY, model=settings.ANTHROPIC_MODEL)
    result = await provider.complete(
        system="Reply with exactly one word.",
        user="Say hello.",
        max_tokens=10,
    )
    assert isinstance(result, str)
    assert len(result.strip()) > 0
```

This needs `pytest-asyncio` to run an `async def test_...`. Check `backend/requirements.txt` and `backend/pytest.ini`/`pyproject.toml`/`setup.cfg` (wherever pytest is configured) for whether it's already present and configured (`asyncio_mode`). If not present, add `pytest-asyncio==0.24.0` to `requirements.txt` and set `asyncio_mode = auto` in whichever config file pytest already reads (check for an existing `[tool.pytest.ini_options]` section before creating a new config file).

- [ ] **Step 4: Run test to verify it's collected and skips cleanly (no API key set in this environment)**

Run: `pytest tests/test_llm_provider.py -v`
Expected: `SKIPPED (ANTHROPIC_API_KEY not set — skipping live API test)` — not a failure, not an error.

- [ ] **Step 5: Write backend/app/core/llm_provider.py**

```python
from abc import ABC, abstractmethod

from anthropic import AsyncAnthropic

from app.config import settings


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        """Returns the model's text response for a single-turn completion."""
        raise NotImplementedError


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return response.content[0].text


_provider: LLMProvider | None = None


def get_llm_provider() -> LLMProvider:
    """FastAPI dependency — routes take `Depends(get_llm_provider)` rather
    than constructing a provider directly, so tests can override it with a
    fake, the same way `get_storage`/`get_db` are overridden. Lazily
    constructs a single AnthropicProvider on first use (not at import
    time) so importing this module never requires ANTHROPIC_API_KEY to be
    set — only actually calling the provider does."""
    global _provider
    if _provider is None:
        _provider = AnthropicProvider(api_key=settings.ANTHROPIC_API_KEY or "", model=settings.ANTHROPIC_MODEL)
    return _provider
```

- [ ] **Step 6: Run the test again**

Run: `pytest tests/test_llm_provider.py -v`
Expected: still `SKIPPED` (no key in this environment) — confirms the test file itself is valid Python and collects correctly, which is what actually matters here since the real call can't be exercised without a key.

- [ ] **Step 7: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 111 passed, 1 skipped (the new LLM test), 0 failed.

- [ ] **Step 8: Commit**

```bash
git add backend/requirements.txt backend/app/config.py backend/app/core/llm_provider.py backend/tests/test_llm_provider.py
git commit -m "feat(backend): LLMProvider abstraction with AnthropicProvider"
```

---

### Task 2: SSRF-guarded URL fetch + text extraction

**Files:**
- Create: `backend/app/core/url_fetch.py`
- Test: `backend/tests/test_url_fetch.py`

**Interfaces:**
- Consumes: `httpx` (existing dependency), `beautifulsoup4` (Task 1).
- Produces: `UrlFetchError` (exception), `async def fetch_and_extract_text(url: str, *, http_client: httpx.AsyncClient | None = None) -> tuple[str, str | None]` (extracted text, page title-or-None) — Task 5 consumes this.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_url_fetch.py
import httpx
import pytest

from app.core.url_fetch import UrlFetchError, _resolve_and_check_public, _validate_url, fetch_and_extract_text


def test_validate_url_rejects_non_http_scheme():
    with pytest.raises(UrlFetchError, match="http"):
        _validate_url("ftp://example.com/file")


def test_resolve_and_check_public_blocks_loopback(monkeypatch):
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("127.0.0.1", 0))]

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="non-public"):
        _resolve_and_check_public("localhost")


def test_resolve_and_check_public_blocks_link_local_metadata_address(monkeypatch):
    # 169.254.169.254 — the AWS/GCP/Azure cloud-metadata endpoint; a classic
    # SSRF target for exfiltrating instance credentials.
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("169.254.169.254", 0))]

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="non-public"):
        _resolve_and_check_public("metadata.internal")


def test_resolve_and_check_public_allows_public_address(monkeypatch):
    def fake_getaddrinfo(hostname, port):
        return [(2, 1, 6, "", ("93.184.216.34", 0))]  # a public IP

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    _resolve_and_check_public("example.com")  # must not raise


def test_resolve_and_check_public_raises_on_dns_failure(monkeypatch):
    import socket

    def fake_getaddrinfo(hostname, port):
        raise socket.gaierror("nope")

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UrlFetchError, match="resolve"):
        _resolve_and_check_public("no-such-host.invalid")


@pytest.mark.asyncio
async def test_fetch_and_extract_text_happy_path(monkeypatch):
    html = "<html><head><title>Senior Engineer</title></head><body><script>ignored()</script><p>Build things.</p></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html)

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    text, title = await fetch_and_extract_text("https://example.com/job", http_client=client)
    await client.aclose()

    assert "Build things." in text
    assert "ignored()" not in text
    assert title == "Senior Engineer"


@pytest.mark.asyncio
async def test_fetch_and_extract_text_raises_on_4xx(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(UrlFetchError, match="404"):
        await fetch_and_extract_text("https://example.com/gone", http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_fetch_and_extract_text_raises_on_oversized_response(monkeypatch):
    big_html = "<html><body>" + ("x" * (2 * 1024 * 1024 + 1)) + "</body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=big_html)

    monkeypatch.setattr("app.core.url_fetch._resolve_and_check_public", lambda hostname: None)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(UrlFetchError, match="too large"):
        await fetch_and_extract_text("https://example.com/huge", http_client=client)
    await client.aclose()


@pytest.mark.asyncio
async def test_fetch_and_extract_text_rejects_redirect_to_private_address_without_requesting_it():
    """Proves the SSRF guard validates each redirect hop's host BEFORE
    issuing the request to it — not just after the fact on the final
    response. The mock handler records every URL it's actually asked to
    serve; if the internal target's path is ever hit, the guard failed to
    stop the request itself, not merely its result."""
    requested_paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        if request.url.path == "/redirect-me":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/secret"})
        return httpx.Response(200, text="should never be reached")

    import ipaddress

    def fake_resolve(hostname: str) -> None:
        # example.com resolves "publicly" for this test; the metadata IP
        # literal is checked directly by ipaddress and correctly fails
        # is_global regardless of this fake — this only needs to let the
        # FIRST hop (example.com) through so the redirect is reached.
        if hostname == "169.254.169.254":
            ip = ipaddress.ip_address(hostname)
            if not ip.is_global:
                from app.core.url_fetch import UrlFetchError

                raise UrlFetchError("That URL points to a non-public address and can't be fetched")

    import app.core.url_fetch as url_fetch_module

    original = url_fetch_module._resolve_and_check_public
    url_fetch_module._resolve_and_check_public = fake_resolve
    try:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with pytest.raises(UrlFetchError, match="non-public"):
            await fetch_and_extract_text("https://example.com/redirect-me", http_client=client)
        await client.aclose()
    finally:
        url_fetch_module._resolve_and_check_public = original

    assert requested_paths == ["/redirect-me"]  # the /secret path was NEVER requested
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_url_fetch.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.url_fetch'`.

- [ ] **Step 3: Write backend/app/core/url_fetch.py**

```python
import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2MB
MAX_REDIRECTS = 3
FETCH_TIMEOUT_SECONDS = 10.0


class UrlFetchError(Exception):
    """Raised for any condition that should surface as a clean 400 to the
    route layer — invalid URL, blocked target, network failure, non-2xx
    response, or an oversized response. Never let a raw exception (a bare
    httpx error, a socket error) escape this module."""


def _resolve_and_check_public(hostname: str) -> None:
    """Resolves `hostname` and raises UrlFetchError if any resolved
    address is private/loopback/link-local/reserved. Resolving (not just
    string-matching the hostname) is what defeats DNS rebinding — a
    public-looking hostname that resolves to a private IP at request
    time, not just literal "localhost"/"127.0.0.1" strings."""
    try:
        addrinfo = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        raise UrlFetchError(f"Could not resolve host: {hostname}")
    for _family, _type, _proto, _canonname, sockaddr in addrinfo:
        ip = ipaddress.ip_address(sockaddr[0])
        if not ip.is_global:
            raise UrlFetchError("That URL points to a non-public address and can't be fetched")


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UrlFetchError("Only http:// and https:// URLs are supported")
    if not parsed.hostname:
        raise UrlFetchError("That doesn't look like a valid URL")
    _resolve_and_check_public(parsed.hostname)


async def fetch_and_extract_text(
    url: str, *, http_client: httpx.AsyncClient | None = None
) -> tuple[str, str | None]:
    """Fetches `url` (SSRF-guarded) and returns (extracted_text, page_title).
    Raises UrlFetchError on any failure. `http_client` is injectable for
    tests (via httpx.MockTransport) — production callers omit it and get a
    real client with a hard timeout.

    Redirects are followed MANUALLY, one hop at a time, with
    `follow_redirects=False` on every request — httpx's own
    `follow_redirects=True` performs every hop's request internally
    before ever returning control to this function, so validating only
    the FINAL response's host (after the fact) doesn't stop the request
    to an internal hop from having already been made; it only stops the
    body from being used. Validating each `Location` target BEFORE
    following it is what actually prevents the outbound request to a
    private/internal address, not just the data it would return.
    """
    _validate_url(url)

    client = http_client or httpx.AsyncClient(timeout=FETCH_TIMEOUT_SECONDS)
    owns_client = http_client is None
    try:
        current_url = url
        redirects_followed = 0
        while True:
            try:
                response = await client.get(current_url, follow_redirects=False)
            except httpx.HTTPError as exc:
                raise UrlFetchError(f"Could not fetch that URL: {exc}")

            if response.is_redirect:
                redirects_followed += 1
                if redirects_followed > MAX_REDIRECTS:
                    raise UrlFetchError("Too many redirects")
                location = response.headers.get("location")
                if not location:
                    raise UrlFetchError("Received a redirect with no destination")
                current_url = str(httpx.URL(current_url).join(location))
                _validate_url(current_url)  # scheme + resolve-and-check BEFORE the next hop is requested
                continue
            break

        if response.status_code >= 400:
            raise UrlFetchError(f"That URL returned an error ({response.status_code})")

        # NOTE (accepted, not fixed this task): the response body is fully
        # buffered by httpx before this length check runs, so a slow/huge
        # response still costs the memory to download before being
        # rejected — a true fix needs a streaming read (`client.stream`)
        # that aborts once MAX_RESPONSE_BYTES is exceeded. Deferred: this
        # is an authenticated, per-user feature, not an anonymous public
        # endpoint, and the existing global rate limits bound how often
        # any one user can trigger it.
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise UrlFetchError("That page is too large to import")

        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        title = soup.title.string.strip() if soup.title and soup.title.string else None
        return text, title
    finally:
        if owns_client:
            await client.aclose()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_url_fetch.py -v`
Expected: PASS (9/9).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 120 passed, 1 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/url_fetch.py backend/tests/test_url_fetch.py
git commit -m "feat(backend): SSRF-guarded URL fetch + text extraction for JD import"
```

---

### Task 3: `JobDescription` model + migration + `User` relationship

**Files:**
- Create: `backend/app/models/job_description.py`
- Modify: `backend/app/models/user.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/migrations/versions/0003_job_descriptions.py` (via autogenerate)
- Test: `backend/tests/test_job_description_model.py`

**Interfaces:**
- Consumes: `Base` (`app/database.py`), `utcnow` (`app/core/timeutil.py`).
- Produces: `JobDescription` model, `User.job_descriptions` relationship — Tasks 5-6 consume both.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_job_description_model.py
import uuid

from app.models.job_description import JobDescription
from app.models.user import User, UserRole


def test_create_job_description_and_access_via_user_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-owner@example.com", password_hash="x", full_name="JD Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    jd1 = JobDescription(user_id=user.id, title="Backend Engineer", source="pasted", raw_text="Build APIs.")
    jd2 = JobDescription(
        user_id=user.id, title="Frontend Engineer", source="url", source_url="https://example.com/job",
        raw_text="Build UIs.",
    )
    db_session.add_all([jd1, jd2])
    db_session.commit()

    fetched_user = db_session.get(User, user.id)
    assert len(fetched_user.job_descriptions) == 2
    titles = {jd.title for jd in fetched_user.job_descriptions}
    assert titles == {"Backend Engineer", "Frontend Engineer"}


def test_job_description_deleted_when_user_deleted(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-cascade@example.com", password_hash="x", full_name="Cascade",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()
    db_session.add(JobDescription(user_id=user.id, title="Temp", source="pasted", raw_text="x"))
    db_session.commit()

    db_session.delete(user)
    db_session.commit()

    remaining = db_session.query(JobDescription).count()
    assert remaining == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_job_description_model.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.job_description'`.

- [ ] **Step 3: Write backend/app/models/job_description.py**

```python
from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.database import Base

if TYPE_CHECKING:
    from app.models.user import User


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)  # "pasted" | "url"
    source_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped["User"] = relationship(back_populates="job_descriptions")
```

- [ ] **Step 4: Update backend/app/models/user.py**

Add the import (alongside the existing `Resume` import in the `TYPE_CHECKING` block):

```python
    from app.models.job_description import JobDescription
```

Add the relationship (alongside `resume`, inside the `User` class):

```python
    job_descriptions: Mapped[list["JobDescription"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
```

(No `uselist=False` here — unlike `resume`, this is genuinely one-to-many.)

- [ ] **Step 5: Update backend/app/models/__init__.py**

Add the import and `__all__` entry, alphabetically:

```python
from app.models.job_description import JobDescription
```

Add `"JobDescription"` to `__all__`, alphabetically.

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_job_description_model.py -v`
Expected: PASS (2/2).

- [ ] **Step 7: Generate the migration**

Run (from `backend/`): `alembic revision --autogenerate -m "add job_descriptions table"`
Expected: creates `backend/migrations/versions/<hash>_add_job_descriptions_table.py` with a `create_table("job_descriptions", ...)` call matching the model's columns, chained to `0d8a036edd6a` (the resumes migration) as `down_revision`.

Rename that file to `backend/migrations/versions/0003_job_descriptions.py`.

- [ ] **Step 8: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 122 passed, 1 skipped, 0 failed.

- [ ] **Step 9: Commit**

```bash
git add backend/app/models/job_description.py backend/app/models/user.py backend/app/models/__init__.py backend/migrations/versions/0003_job_descriptions.py backend/tests/test_job_description_model.py
git commit -m "feat(backend): JobDescription model + migration"
```

---

### Task 4: `JobDescriptionCreate` schema (mutual-exclusivity validation)

**Files:**
- Create: `backend/app/schemas/job_description.py`
- Test: `backend/tests/test_job_description_schema.py`

**Interfaces:**
- Produces: `JobDescriptionCreate` (Pydantic model: `title: str | None`, `text: str | None`, `url: str | None`, validated so exactly one of `text`/`url` is set) — Task 5 consumes this as the POST body.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_job_description_schema.py
import pytest
from pydantic import ValidationError

from app.schemas.job_description import JobDescriptionCreate


def test_accepts_text_only():
    payload = JobDescriptionCreate(text="Build things.")
    assert payload.text == "Build things."
    assert payload.url is None


def test_accepts_url_only():
    payload = JobDescriptionCreate(url="https://example.com/job")
    assert payload.url == "https://example.com/job"
    assert payload.text is None


def test_rejects_neither_text_nor_url():
    with pytest.raises(ValidationError, match="exactly one"):
        JobDescriptionCreate()


def test_rejects_both_text_and_url():
    with pytest.raises(ValidationError, match="exactly one"):
        JobDescriptionCreate(text="Build things.", url="https://example.com/job")


def test_accepts_optional_title():
    payload = JobDescriptionCreate(title="My Dream Job", text="Build things.")
    assert payload.title == "My Dream Job"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_job_description_schema.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.schemas.job_description'`.

- [ ] **Step 3: Write backend/app/schemas/job_description.py**

```python
from pydantic import BaseModel, model_validator


class JobDescriptionCreate(BaseModel):
    title: str | None = None
    text: str | None = None
    url: str | None = None

    @model_validator(mode="after")
    def check_exactly_one_source(self) -> "JobDescriptionCreate":
        provided = [v for v in (self.text, self.url) if v]
        if len(provided) != 1:
            raise ValueError("Provide exactly one of `text` or `url`")
        return self
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_job_description_schema.py -v`
Expected: PASS (5/5).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 127 passed, 1 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/schemas/job_description.py backend/tests/test_job_description_schema.py
git commit -m "feat(backend): JobDescriptionCreate schema with mutual-exclusivity validation"
```

---

### Task 5: `POST /api/job-descriptions`

**Files:**
- Create: `backend/app/api/job_descriptions.py` (this task only adds the POST route; Task 6 adds the rest to the same file)
- Test: `backend/tests/test_job_description_create.py`

**Interfaces:**
- Consumes: `JobDescriptionCreate` (Task 4), `fetch_and_extract_text`/`UrlFetchError` (Task 2), `JobDescription` model (Task 3), `get_current_user`/`require_csrf_header` (`app/core/deps.py`).
- Produces: `POST /api/job-descriptions` → `{"data": {id, title, source, source_url, raw_text, created_at}, "error": null}`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_create.py
import uuid

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client(db_session):
    user = User(
        id=str(uuid.uuid4()), email="jd-create@example.com", password_hash="x", full_name="Creator",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user


def test_create_from_pasted_text(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"text": "We need a backend engineer who loves Python."}, headers=CSRF
    )
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["source"] == "pasted"
    assert body["source_url"] is None
    assert "Python" in body["raw_text"]
    assert body["title"]  # defaulted from the text


def test_create_with_explicit_title_overrides_default(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"title": "Dream Job", "text": "Build things."}, headers=CSRF
    )
    assert resp.json()["data"]["title"] == "Dream Job"


def test_create_requires_auth(client):
    test_client, user = client
    test_client.cookies.clear()
    resp = test_client.post("/api/job-descriptions", json={"text": "x"}, headers=CSRF)
    assert resp.status_code == 401


def test_create_requires_csrf(client):
    test_client, user = client
    resp = test_client.post("/api/job-descriptions", json={"text": "x"})
    assert resp.status_code == 403


def test_create_rejects_oversized_text(client):
    test_client, user = client
    resp = test_client.post(
        "/api/job-descriptions", json={"text": "x" * 50_001}, headers=CSRF
    )
    assert resp.status_code == 400


def test_create_rejects_neither_text_nor_url(client):
    test_client, user = client
    resp = test_client.post("/api/job-descriptions", json={}, headers=CSRF)
    assert resp.status_code == 422


def test_create_from_url_uses_page_title_and_fetched_text(client, monkeypatch):
    test_client, user = client

    async def fake_fetch(url, *, http_client=None):
        return "Extracted job text.", "Fetched Page Title"

    monkeypatch.setattr("app.api.job_descriptions.fetch_and_extract_text", fake_fetch)

    resp = test_client.post("/api/job-descriptions", json={"url": "https://example.com/job"}, headers=CSRF)
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["source"] == "url"
    assert body["source_url"] == "https://example.com/job"
    assert body["raw_text"] == "Extracted job text."
    assert body["title"] == "Fetched Page Title"


def test_create_from_url_surfaces_fetch_failure_as_400(client, monkeypatch):
    test_client, user = client

    from app.core.url_fetch import UrlFetchError

    async def fake_fetch(url, *, http_client=None):
        raise UrlFetchError("That URL points to a non-public address and can't be fetched")

    monkeypatch.setattr("app.api.job_descriptions.fetch_and_extract_text", fake_fetch)

    resp = test_client.post("/api/job-descriptions", json={"url": "http://169.254.169.254/"}, headers=CSRF)
    assert resp.status_code == 400
    assert "non-public" in resp.json()["error"]["message"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_create.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.job_descriptions'`.

- [ ] **Step 3: Write backend/app/api/job_descriptions.py**

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.url_fetch import UrlFetchError, fetch_and_extract_text
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User
from app.schemas.job_description import JobDescriptionCreate

router = APIRouter()

MAX_RAW_TEXT_LENGTH = 50_000
DEFAULT_TITLE_LENGTH = 60


def _summarize(jd: JobDescription) -> dict:
    return {
        "id": jd.id,
        "title": jd.title,
        "source": jd.source,
        "created_at": jd.created_at.isoformat(),
    }


def _serialize(jd: JobDescription) -> dict:
    return {**_summarize(jd), "source_url": jd.source_url, "raw_text": jd.raw_text}


@router.post("", dependencies=[Depends(require_csrf_header)], status_code=status.HTTP_201_CREATED)
async def create_job_description(
    payload: JobDescriptionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.url:
        try:
            raw_text, page_title = await fetch_and_extract_text(payload.url)
        except UrlFetchError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        source = "url"
        source_url = payload.url
        default_title = page_title or payload.url
    else:
        raw_text = payload.text
        source = "pasted"
        source_url = None
        default_title = raw_text[:DEFAULT_TITLE_LENGTH]

    if len(raw_text) > MAX_RAW_TEXT_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job description exceeds the {MAX_RAW_TEXT_LENGTH:,}-character limit",
        )
    if not raw_text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No text could be extracted")

    title = (payload.title or default_title).strip()[:255] or "Untitled"

    jd = JobDescription(
        user_id=current_user.id,
        title=title,
        source=source,
        source_url=source_url,
        raw_text=raw_text,
    )
    db.add(jd)
    db.commit()
    db.refresh(jd)
    return {"data": _serialize(jd), "error": None}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_description_create.py -v`
Expected: PASS (8/8).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 135 passed, 1 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/tests/test_job_description_create.py
git commit -m "feat(backend): POST /api/job-descriptions"
```

---

### Task 6: `GET` (list) + `GET` (detail) + `DELETE`

**Files:**
- Modify: `backend/app/api/job_descriptions.py`
- Test: `backend/tests/test_job_description_list_detail_delete.py`

**Interfaces:**
- Consumes: `JobDescription` model, `_summarize`/`_serialize` (Task 5, same file).
- Produces: `GET /api/job-descriptions` (list, summaries only), `GET /api/job-descriptions/{id}` (detail), `DELETE /api/job-descriptions/{id}`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_job_description_list_detail_delete.py
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.job_descriptions import router as jd_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session):
    user_a = User(id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER)
    user_b = User(id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add_all([user_a, user_b])
    db_session.commit()

    jd_a1 = JobDescription(user_id=user_a.id, title="A's First JD", source="pasted", raw_text="text one")
    jd_a2 = JobDescription(user_id=user_a.id, title="A's Second JD", source="pasted", raw_text="text two")
    db_session.add_all([jd_a1, jd_a2])
    db_session.commit()

    app = FastAPI()
    app.include_router(jd_router, prefix="/api/job-descriptions")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, user_a, user_b, jd_a1, jd_a2


def test_list_returns_only_own_jds_as_summaries(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/job-descriptions")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert len(body) == 2
    assert "raw_text" not in body[0]  # summary only, not the full text
    titles = {item["title"] for item in body}
    assert titles == {"A's First JD", "A's Second JD"}


def test_list_returns_empty_for_user_with_none(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/job-descriptions")
    assert resp.status_code == 200
    assert resp.json()["data"] == []


def test_detail_returns_full_text_for_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 200
    assert resp.json()["data"]["raw_text"] == "text one"


def test_detail_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 404


def test_detail_404s_for_nonexistent_id(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get(f"/api/job-descriptions/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_delete_removes_own_jd(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}", headers=CSRF)
    assert resp.status_code == 200
    assert client.get("/api/job-descriptions").json()["data"].__len__() == 1


def test_delete_404s_for_non_owner(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}", headers=CSRF)
    assert resp.status_code == 404


def test_delete_requires_csrf(client_and_users):
    client, user_a, user_b, jd_a1, jd_a2 = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete(f"/api/job-descriptions/{jd_a1.id}")
    assert resp.status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_job_description_list_detail_delete.py -v`
Expected: FAIL — 404s on routes that don't exist yet.

- [ ] **Step 3: Append to backend/app/api/job_descriptions.py**

```python
from sqlalchemy import select

# (add this import alongside the existing ones at the top of the file)
```

```python
@router.get("")
def list_job_descriptions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jds = db.scalars(
        select(JobDescription)
        .where(JobDescription.user_id == current_user.id)
        .order_by(JobDescription.created_at.desc())
    ).all()
    return {"data": [_summarize(jd) for jd in jds], "error": None}


@router.get("/{job_description_id}")
def get_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    return {"data": _serialize(jd), "error": None}


@router.delete("/{job_description_id}", dependencies=[Depends(require_csrf_header)])
def delete_job_description(
    job_description_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jd = db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == current_user.id
        )
    )
    if jd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description not found")
    db.delete(jd)
    db.commit()
    return {"data": {"deleted": True}, "error": None}
```

Note: `/{job_description_id}` routes must be defined AFTER the bare `POST ""`/`GET ""` routes in the file (FastAPI matches in registration order; this ordering already avoids any collision here since `""` and `/{job_description_id}` are structurally distinct paths, but keep list/detail/delete grouped together at the end of the file for readability).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_job_description_list_detail_delete.py -v`
Expected: PASS (8/8).

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 143 passed, 1 skipped, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/job_descriptions.py backend/tests/test_job_description_list_detail_delete.py
git commit -m "feat(backend): GET list/detail + DELETE for job descriptions"
```

---

### Task 7: Wire `job_descriptions` router into `main.py`

**Files:**
- Modify: `backend/app/main.py`
- Test: append one test to `backend/tests/test_app_wiring.py`

**Interfaces:**
- Consumes: `app.api.job_descriptions.router` (Tasks 5-6).
- Produces: `/api/job-descriptions/*` reachable on the fully-wired app.

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_app_wiring.py`:

```python
def test_job_descriptions_router_is_mounted(real_app_client):
    resp = real_app_client.get("/api/job-descriptions")
    assert resp.status_code == 401  # unauthenticated — proves the route exists and is auth-gated
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_app_wiring.py::test_job_descriptions_router_is_mounted -v`
Expected: FAIL with 404 (router not mounted).

- [ ] **Step 3: Modify backend/app/main.py**

Change the import line:

```python
from app.api import admin, auth, job_descriptions, profile, resume
```

Add the include, alongside the other three:

```python
app.include_router(job_descriptions.router, prefix="/api/job-descriptions", tags=["job-descriptions"])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_app_wiring.py::test_job_descriptions_router_is_mounted -v`
Expected: PASS.

- [ ] **Step 5: Run the full backend suite**

Run: `pytest -v` (from `backend/`)
Expected: 144 passed, 1 skipped, 0 failed.

- [ ] **Step 6: Manual smoke test**

Run `uvicorn app.main:app --reload` (from `backend/`) and confirm `/api/job-descriptions` appears in the Swagger UI at `/docs` with POST/GET/DELETE methods.

- [ ] **Step 7: Commit**

```bash
git add backend/app/main.py backend/tests/test_app_wiring.py
git commit -m "feat(backend): wire job_descriptions router into the app"
```

---

### Task 8: Frontend — types + proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts` (append)
- Create: `frontend/src/app/api/job-descriptions/route.ts` (POST, GET)
- Create: `frontend/src/app/api/job-descriptions/[id]/route.ts` (GET, DELETE)

**Interfaces:**
- Consumes: `proxyToBackend`, `backendFetch`/`serverGet` (`@/lib/proxy`, `@/lib/api` — Phase 1/Spec 1, unchanged).
- Produces: `JobDescriptionSummary`, `JobDescription` types in `@/lib/types` — Tasks 9-11 import these. Browser-reachable `POST/GET /api/job-descriptions`, `GET/DELETE /api/job-descriptions/[id]`.

- [ ] **Step 1: Append to frontend/src/lib/types.ts**

```typescript
export type JobDescriptionSummary = {
  id: string;
  title: string;
  source: "pasted" | "url";
  created_at: string;
};

export type JobDescription = JobDescriptionSummary & {
  source_url: string | null;
  raw_text: string;
};
```

- [ ] **Step 2: Write frontend/src/app/api/job-descriptions/route.ts**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/job-descriptions", request, { csrf: true });
}

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/job-descriptions", request);
}
```

- [ ] **Step 3: Write frontend/src/app/api/job-descriptions/[id]/route.ts**

```typescript
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/job-descriptions/${id}`, request);
}

export async function DELETE(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/job-descriptions/${id}`, request, { csrf: true });
}
```

Before writing this, read `frontend/src/app/api/resume/route.ts` and any existing `[id]`-shaped dynamic route in the codebase (check `frontend/src/app/(app)/admin/` or similar) to confirm the exact `params` shape this Next.js version expects (some versions use a plain object, some a `Promise` — Spec 1 didn't need a dynamic API route, so there's no direct precedent in this codebase; verify against the installed Next.js version's own docs at `node_modules/next/dist/docs/` per this project's `AGENTS.md` instruction before assuming the `Promise<{ id: string }>` shape above is correct).

- [ ] **Step 4: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/app/api/job-descriptions
git commit -m "feat(frontend): job description types + proxy routes"
```

---

### Task 9: Frontend — `JobDescriptionForm` component

**Files:**
- Create: `frontend/src/components/job-descriptions/JobDescriptionForm.tsx`

**Interfaces:**
- Consumes: `POST /api/job-descriptions` (Task 8), `@/components/ui/{button,input,label}` (Phase 1).
- Produces: `JobDescriptionForm` component — Task 10's list page renders this.

- [ ] **Step 1: Write frontend/src/components/job-descriptions/JobDescriptionForm.tsx**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Mode = "paste" | "url";

export function JobDescriptionForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("paste");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const body: Record<string, string> = {};
      if (title.trim()) body.title = title.trim();
      if (mode === "paste") body.text = text;
      else body.url = url;

      const res = await fetch("/api/job-descriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        let message = "Couldn't save that job description";
        try {
          const responseBody = await res.json();
          message = responseBody.error?.message ?? message;
        } catch {
          // non-JSON error body — fall back to the generic message
        }
        setError(message);
        return;
      }
      setTitle("");
      setText("");
      setUrl("");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex gap-2">
        <Button type="button" variant={mode === "paste" ? "default" : "outline"} size="sm" onClick={() => setMode("paste")}>
          Paste text
        </Button>
        <Button type="button" variant={mode === "url" ? "default" : "outline"} size="sm" onClick={() => setMode("url")}>
          From a URL
        </Button>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label htmlFor="jd-title">Title (optional)</Label>
        <Input id="jd-title" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Senior Backend Engineer at Acme" />
      </div>

      {mode === "paste" ? (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jd-text">Job description</Label>
          <textarea
            id="jd-text"
            required
            className="min-h-40 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
      ) : (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jd-url">Job posting URL</Label>
          <Input
            id="jd-url"
            type="url"
            required
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://..."
          />
        </div>
      )}

      <Button type="submit" disabled={submitting} className="w-fit">
        {submitting ? "Saving..." : "Save job description"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </form>
  );
}
```

- [ ] **Step 2: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/job-descriptions/JobDescriptionForm.tsx
git commit -m "feat(frontend): JobDescriptionForm component"
```

---

### Task 10: Frontend — `/job-descriptions` list page

**Files:**
- Create: `frontend/src/app/(app)/job-descriptions/page.tsx`

**Interfaces:**
- Consumes: `serverGet<JobDescriptionSummary[]>` (Task 8's types, `@/lib/api`'s existing `serverGet`), `JobDescriptionForm` (Task 9).
- Produces: `/job-descriptions` page — Task 12 links the Sidebar here.

- [ ] **Step 1: Write frontend/src/app/(app)/job-descriptions/page.tsx**

```tsx
import Link from "next/link";

import { JobDescriptionForm } from "@/components/job-descriptions/JobDescriptionForm";
import { serverGet } from "@/lib/api";
import type { JobDescriptionSummary } from "@/lib/types";

export default async function JobDescriptionsPage() {
  const { body } = await serverGet<JobDescriptionSummary[]>("/api/job-descriptions");
  const jobDescriptions = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Job Descriptions</h1>

      <JobDescriptionForm />

      <div className="mt-10 flex flex-col gap-3">
        {jobDescriptions.length === 0 ? (
          <p className="text-sm text-muted-foreground">No job descriptions saved yet.</p>
        ) : (
          jobDescriptions.map((jd) => (
            <Link
              key={jd.id}
              href={`/job-descriptions/${jd.id}`}
              className="flex items-center justify-between rounded-lg border border-border/60 p-4 transition-colors hover:bg-muted"
            >
              <div>
                <p className="text-sm font-medium">{jd.title}</p>
                <p className="text-xs text-muted-foreground">
                  {jd.source === "url" ? "From URL" : "Pasted"} — {new Date(jd.created_at).toLocaleDateString()}
                </p>
              </div>
            </Link>
          ))
        )}
      </div>
    </main>
  );
}
```

- [ ] **Step 2: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 3: Commit**

```bash
git add "frontend/src/app/(app)/job-descriptions/page.tsx"
git commit -m "feat(frontend): job descriptions list page"
```

---

### Task 11: Frontend — `/job-descriptions/[id]` detail page

**Files:**
- Create: `frontend/src/app/(app)/job-descriptions/[id]/page.tsx`

**Interfaces:**
- Consumes: `serverGet<JobDescription>` (`@/lib/api`), `DELETE /api/job-descriptions/[id]` (Task 8).
- Produces: `/job-descriptions/[id]` page.

- [ ] **Step 1: Write frontend/src/app/(app)/job-descriptions/[id]/page.tsx**

```tsx
import { notFound } from "next/navigation";

import { DeleteJobDescriptionButton } from "@/components/job-descriptions/DeleteJobDescriptionButton";
import { serverGet } from "@/lib/api";
import type { JobDescription } from "@/lib/types";

export default async function JobDescriptionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobDescription>(`/api/job-descriptions/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const jd = body.data;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{jd.title}</h1>
          <p className="text-sm text-muted-foreground">
            {jd.source === "url" ? `From ${jd.source_url}` : "Pasted"} — saved{" "}
            {new Date(jd.created_at).toLocaleDateString()}
          </p>
        </div>
        <DeleteJobDescriptionButton id={jd.id} />
      </div>
      <pre className="whitespace-pre-wrap rounded-lg border border-border/60 p-6 text-sm">{jd.raw_text}</pre>
    </main>
  );
}
```

- [ ] **Step 2: Write frontend/src/components/job-descriptions/DeleteJobDescriptionButton.tsx**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";

export function DeleteJobDescriptionButton({ id }: { id: string }) {
  const router = useRouter();
  const [deleting, setDeleting] = useState(false);

  async function handleDelete() {
    setDeleting(true);
    try {
      await fetch(`/api/job-descriptions/${id}`, { method: "DELETE" });
      router.push("/job-descriptions");
      router.refresh();
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Button variant="destructive" size="sm" onClick={handleDelete} disabled={deleting}>
      {deleting ? "Deleting..." : "Delete"}
    </Button>
  );
}
```

(Single-click delete per the design's "closer to a bookmark than a precious document" rationale — no two-step confirm here, unlike the resume's `DELETE`.)

- [ ] **Step 3: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 4: Commit**

```bash
git add "frontend/src/app/(app)/job-descriptions/[id]/page.tsx" frontend/src/components/job-descriptions/DeleteJobDescriptionButton.tsx
git commit -m "feat(frontend): job description detail page + delete"
```

---

### Task 12: Frontend — Sidebar nav wiring

**Files:**
- Modify: `frontend/src/components/layout/Sidebar.tsx`

**Interfaces:**
- Consumes: nothing new — just adds a nav entry pointing at Task 10's page.
- Produces: a live "Job Descriptions" Sidebar link.

**Note:** read `frontend/src/components/layout/Sidebar.tsx` in full before editing — as of this plan's writing, no existing disabled placeholder matches "Job Descriptions" (the closest are "Find Jobs" `/jobs` and "Resume Tailor" `/tailor`, which are for later specs, not this one). Confirm that's still true — the file may have changed since this plan was written — then add a NEW enabled entry rather than repurposing an unrelated placeholder.

- [ ] **Step 1: Add the import**

Add `ClipboardList` to the `lucide-react` import list (alongside `Bookmark`, `Briefcase`, etc.).

- [ ] **Step 2: Add the nav item**

Insert into `NAV_ITEMS`, after `"Career Profile"` and before `"Find Jobs"`:

```typescript
  { label: "Job Descriptions", href: "/job-descriptions", enabled: true, icon: ClipboardList },
```

- [ ] **Step 3: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 4: Run `npm run build`**

Must succeed, and the route list must include `/job-descriptions` and `/job-descriptions/[id]`.

- [ ] **Step 5: Manual verification**

With both servers running, log in, click "Job Descriptions" in the sidebar, paste a JD, confirm it appears in the list, click into it, confirm the full text renders, delete it, confirm it's gone from the list. Then try the URL-fetch path against a real public job posting URL, and against `http://169.254.169.254/` to confirm the SSRF guard rejects it with a clean error rather than a 500.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/layout/Sidebar.tsx
git commit -m "feat(frontend): wire Job Descriptions into the Sidebar"
```

---

## Final Verification

- [ ] **Backend:** from `backend/`, run `pytest -v` — expect 144 passed, 1 skipped, 0 failed (the skip is the no-API-key LLM test; if a real key is present in this environment it should PASS instead of skip — either outcome is fine, a FAIL is not).
- [ ] **Frontend:** from `frontend/`, run `npm run test` — expect all pre-existing 27 tests still passing (this spec adds no new frontend unit tests — the new surfaces are pages/components verified manually and proxy routes with no pure-function logic to unit test).
- [ ] **Frontend build:** from `frontend/`, run `npm run build` — expect a successful production build with no type errors.
- [ ] **End-to-end manual walkthrough:** with both servers running, in a fresh browser profile: log in → visit `/job-descriptions` → paste a JD, confirm it saves and appears in the list → click in, confirm full text → delete it, confirm it's gone → paste-fetch a real job URL, confirm it saves with the page title as the default title → attempt `http://169.254.169.254/` and confirm a clean 400-shaped error, not a crash.
