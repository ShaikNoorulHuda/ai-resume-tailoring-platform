from abc import ABC, abstractmethod
from datetime import datetime

import httpx
from anthropic import AsyncAnthropic
from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.core.provider_settings import require_enabled
from app.database import get_db


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        """Returns the model's text response for a single-turn completion.

        `json_mode=True` tells providers with a native structured-output
        switch (Ollama's `format: "json"`) to constrain the response to a
        single JSON value; providers without one ignore it and rely on the
        prompt's own "return only JSON" instruction."""
        raise NotImplementedError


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
        # Clamped, not just documented as "expected non-negative" -- a
        # negative retry_count would make range(self._retry_count + 1)
        # empty, so complete()'s loop body would never run and the
        # function would fall through returning None instead of either
        # completing or raising.
        self._retry_count = max(0, retry_count)

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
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

        # Deliberately no backoff and no narrowing to "retryable" exception
        # types (a bad API key or malformed request gets retried exactly
        # like a transient 429/network blip) -- per
        # docs/superpowers/specs/2026-09-10-phase5-provider-config-design.md,
        # this is a synchronous, user-facing request already inside an
        # HTTP request/response cycle; a backoff would just make the
        # caller's request hang longer, and the admin-configured
        # retry_count is expected to stay small (this repo has no
        # exception-classification layer for the Anthropic SDK to narrow
        # against today).
        for attempt in range(self._retry_count + 1):
            try:
                response = await self._client.messages.create(**kwargs)
                return response.content[0].text
            except Exception:  # noqa: BLE001 -- re-raised verbatim once retries are exhausted
                if attempt == self._retry_count:
                    raise


class OllamaProvider(LLMProvider):
    """Talks to a local Ollama server's /api/chat endpoint -- no API key,
    no per-token cost, runs entirely on the user's own machine. Mirrors
    AnthropicProvider's constructor shape (temperature/max_tokens_cap/
    retry_count/timeout_seconds) so get_llm_provider's caller-facing
    contract doesn't change based on which provider is selected."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        temperature: float | None = None,
        max_tokens_cap: int | None = None,
        retry_count: int = 0,
        timeout_seconds: float | None = None,
        client: httpx.AsyncClient | None = None,
    ):
        # A local model can take much longer than Anthropic's hosted API to
        # produce a long completion (no dedicated inference hardware), so
        # the default timeout is generous rather than reusing Anthropic's.
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout_seconds if timeout_seconds is not None else 300.0
        )
        self._model = model
        self._temperature = temperature
        self._max_tokens_cap = max_tokens_cap
        self._retry_count = max(0, retry_count)

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        effective_max_tokens = (
            min(max_tokens, self._max_tokens_cap) if self._max_tokens_cap is not None else max_tokens
        )
        options: dict = {"num_predict": effective_max_tokens}
        if self._temperature is not None:
            options["temperature"] = self._temperature
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": options,
        }
        if json_mode:
            # Ollama's grammar-constrained JSON output: the model literally
            # cannot emit prose, code fences or <think> blocks around the
            # object, which is where small local models most often break
            # the "return only JSON" instruction.
            payload["format"] = "json"

        # Same "no backoff, no exception narrowing" retry policy as
        # AnthropicProvider.complete() -- see that method's comment.
        for attempt in range(self._retry_count + 1):
            try:
                response = await self._client.post("/api/chat", json=payload)
                response.raise_for_status()
                return response.json()["message"]["content"]
            except Exception:  # noqa: BLE001 -- re-raised verbatim once retries are exhausted
                if attempt == self._retry_count:
                    raise


_provider: LLMProvider | None = None
_provider_config_updated_at: datetime | None = None


def _build_anthropic_provider(config: dict) -> AnthropicProvider:
    """The actual AnthropicProvider(...) construction, factored out of
    get_llm_provider so get_llm_provider_for_background can build the same
    provider without a request-scoped `db`/provider_settings row -- both
    call this rather than duplicating the constructor call."""
    return AnthropicProvider(
        api_key=settings.ANTHROPIC_API_KEY or "",
        model=config.get("model") or settings.ANTHROPIC_MODEL,
        temperature=config.get("temperature"),
        max_tokens_cap=config.get("max_tokens_cap"),
        retry_count=config.get("retry_count") or 0,
        timeout_seconds=config.get("timeout_seconds"),
    )


def get_llm_provider(db: Session = Depends(get_db)) -> LLMProvider:
    """FastAPI dependency — routes take `Depends(get_llm_provider)` rather
    than constructing a provider directly, so tests can override it with a
    fake, the same way `get_storage`/`get_db` are overridden.

    Checks provider_settings["anthropic"].enabled on every call (via
    require_enabled — shared with get_job_provider, see
    app/core/provider_settings.py) and raises
    provider_settings.ProviderDisabledError when an admin has turned the
    provider off. ProviderDisabledError is caught by a dedicated
    @app.exception_handler in main.py, NOT by any route's own try/except —
    FastAPI resolves `Depends(get_llm_provider)` before a route's function
    body (and its try block) ever runs.

    The singleton is rebuilt whenever the DB config's updated_at is newer
    than what the cached instance was built from — the one place the
    "lazy singleton, built once" pattern has to change, since admin edits
    to model/temperature/max_tokens_cap/retry_count/timeout_seconds must
    take effect without a process restart. `row.updated_at` is a NOT NULL
    column, always populated by the get_or_create inside require_enabled,
    so comparing it directly (without an extra `_provider is None` check)
    is enough: `_provider`/`_provider_config_updated_at` are always
    assigned together below, so the first call's `_provider_config_updated_at
    is None` already can't equal any real `row.updated_at`.

    E2E_FAKE_PROVIDERS (off by default, see app/config.py) short-circuits
    to app/core/fake_providers.FakeLLMProvider before any of the above --
    same reasoning as get_job_provider's identical check.

    AI_PROVIDER=="demo" short-circuits to app/core/demo_providers.DemoLLMProvider
    the same way, before require_enabled -- demo mode is a distinct provider
    identity from "anthropic" entirely, not gated by that provider's own
    admin enabled/disabled toggle, and must work on a fresh deployment with
    no provider_settings rows populated at all.

    AI_PROVIDER=="ollama" short-circuits to OllamaProvider for the same
    reason as demo mode: it's a distinct provider identity with no
    provider_settings row of its own (there's nothing for an admin to
    disable), pointed at a server the user runs themselves rather than
    Anthropic's."""
    if settings.E2E_FAKE_PROVIDERS:
        from app.core.fake_providers import FakeLLMProvider

        return FakeLLMProvider()
    if settings.AI_PROVIDER == "demo":
        from app.core.demo_providers import DemoLLMProvider

        return DemoLLMProvider()
    if settings.AI_PROVIDER == "ollama":
        return OllamaProvider(base_url=settings.OLLAMA_BASE_URL, model=settings.OLLAMA_MODEL, temperature=settings.OLLAMA_TEMPERATURE)
    row = require_enabled(db, "anthropic", "llm", "AI features are currently disabled by an administrator")

    global _provider, _provider_config_updated_at
    if row.updated_at != _provider_config_updated_at:
        _provider = _build_anthropic_provider(row.config or {})
        _provider_config_updated_at = row.updated_at
    return _provider


def get_llm_provider_for_background(db: Session | None = None) -> LLMProvider:
    """Same provider construction as get_llm_provider, for callers with no
    FastAPI request to depend on (app/core/bulk_ops.py's/bulk_tailor.py's
    BackgroundTasks entry points). Still honors E2E_FAKE_PROVIDERS so E2E
    runs never hit the real Anthropic API from a background task either.

    Skips the singleton-caching-by-updated_at dance regardless of `db` --
    background tasks are infrequent enough that a fresh (uncached) build
    per run is cheap, and reusing get_llm_provider's process-global cache
    here would let a request-path and a background-path race over it.

    `db`, when passed, DOES get require_enabled's admin-toggle check run
    against it -- a caller with a session available (both real callers do:
    they open one via SessionLocal() before calling this) has no excuse to
    let a background job silently keep calling a provider an admin just
    disabled. Raises ProviderDisabledError same as get_llm_provider; the
    caller is responsible for catching it and recording the batch as
    failed rather than letting it escape the BackgroundTasks coroutine
    unhandled. Only skipped when `db` is left as None, for a hypothetical
    future caller with genuinely no session to check against."""
    if settings.E2E_FAKE_PROVIDERS:
        from app.core.fake_providers import FakeLLMProvider

        return FakeLLMProvider()
    if settings.AI_PROVIDER == "demo":
        from app.core.demo_providers import DemoLLMProvider

        return DemoLLMProvider()
    if settings.AI_PROVIDER == "ollama":
        return OllamaProvider(base_url=settings.OLLAMA_BASE_URL, model=settings.OLLAMA_MODEL, temperature=settings.OLLAMA_TEMPERATURE)
    if db is not None:
        require_enabled(db, "anthropic", "llm", "AI features are currently disabled by an administrator")
    return _build_anthropic_provider({})
