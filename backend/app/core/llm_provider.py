from abc import ABC, abstractmethod
from datetime import datetime

import httpx
from anthropic import AsyncAnthropic
from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.core.provider_settings import active_llm_provider_id, require_enabled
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


# Ollama's default context window depends on its version and the GPU, and a
# prompt longer than the window is cut from the front without an error,
# losing the system prompt first. So the window is set per request, from a
# few fixed sizes: Ollama reloads the model whenever num_ctx changes, and a
# handful of sizes keeps that rare. The 32k cap keeps a 7B model's KV cache
# (qwen2.5:7b: ~1.8GB at 32k) inside an 8GB GPU.
_OLLAMA_CONTEXT_BUCKETS = (8192, 16384, 32768)
_CHARS_PER_TOKEN = 3  # deliberately low (English averages ~4) so estimates err large


def _ollama_context_window(prompt_chars: int, max_output_tokens: int) -> int:
    needed = prompt_chars // _CHARS_PER_TOKEN + max_output_tokens
    return next((size for size in _OLLAMA_CONTEXT_BUCKETS if size >= needed), _OLLAMA_CONTEXT_BUCKETS[-1])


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
        options: dict = {
            "num_predict": effective_max_tokens,
            "num_ctx": _ollama_context_window(len(system) + len(user), effective_max_tokens),
        }
        if self._temperature is not None:
            options["temperature"] = self._temperature
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            # Thinking models (qwen3, deepseek-r1) would otherwise spend the
            # num_predict budget, and minutes of local compute, on reasoning
            # nobody reads. Models without a thinking mode accept and ignore it.
            "think": False,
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

    async def aclose(self) -> None:
        """For one-off instances (the admin Test button); the cached
        request-path instance lives for the whole process."""
        await self._client.aclose()


_provider: LLMProvider | None = None
_provider_cache_key: tuple[str, datetime] | None = None

_DISABLED_MESSAGE = "AI features are currently disabled by an administrator"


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


def build_ollama_provider(config: dict) -> OllamaProvider:
    """Admin config (provider_settings["ollama"].config) wins field by
    field; OLLAMA_MODEL / OLLAMA_TEMPERATURE from the env fill the gaps."""
    temperature = config.get("temperature")
    return OllamaProvider(
        base_url=settings.OLLAMA_BASE_URL,
        model=config.get("model") or settings.OLLAMA_MODEL,
        temperature=temperature if temperature is not None else settings.OLLAMA_TEMPERATURE,
        max_tokens_cap=config.get("max_tokens_cap"),
        retry_count=config.get("retry_count") or 0,
        timeout_seconds=config.get("timeout_seconds"),
    )


def _build_provider(provider_id: str, config: dict) -> LLMProvider:
    if provider_id == "demo-ai":
        from app.core.demo_providers import DemoLLMProvider

        return DemoLLMProvider()
    if provider_id == "ollama":
        return build_ollama_provider(config)
    return _build_anthropic_provider(config)


def get_llm_provider(db: Session = Depends(get_db)) -> LLMProvider:
    """FastAPI dependency — routes take `Depends(get_llm_provider)` rather
    than constructing a provider directly, so tests can override it with a
    fake, the same way `get_storage`/`get_db` are overridden.

    AI_PROVIDER picks the implementation (anthropic | ollama | demo, see
    provider_settings.active_llm_provider_id). Checks that provider's
    provider_settings row's `enabled` on every call (via
    require_enabled — shared with get_job_provider, see
    app/core/provider_settings.py) and raises
    provider_settings.ProviderDisabledError when an admin has turned the
    provider off. ProviderDisabledError is caught by a dedicated
    @app.exception_handler in main.py, NOT by any route's own try/except —
    FastAPI resolves `Depends(get_llm_provider)` before a route's function
    body (and its try block) ever runs.

    The singleton is rebuilt whenever the active provider id or its DB
    config's updated_at differs from what the cached instance was built
    from — the one place the "lazy singleton, built once" pattern has to
    change, since admin edits to model/temperature/max_tokens_cap/
    retry_count/timeout_seconds must take effect without a process restart.
    Caching matters for Ollama too: each OllamaProvider opens its own
    httpx.AsyncClient. `row.updated_at` is a NOT NULL column, always
    populated by the get_or_create inside require_enabled, so the first
    call's `_provider_cache_key is None` can't equal any real key.

    Rows self-heal as enabled, so demo mode still works on a fresh
    deployment with no provider_settings rows populated at all.

    E2E_FAKE_PROVIDERS (off by default, see app/config.py) short-circuits
    to app/core/fake_providers.FakeLLMProvider before any of the above --
    same reasoning as get_job_provider's identical check."""
    if settings.E2E_FAKE_PROVIDERS:
        from app.core.fake_providers import FakeLLMProvider

        return FakeLLMProvider()
    provider_id = active_llm_provider_id()
    row = require_enabled(db, provider_id, "llm", _DISABLED_MESSAGE)

    global _provider, _provider_cache_key
    cache_key = (provider_id, row.updated_at)
    if cache_key != _provider_cache_key:
        _provider = _build_provider(provider_id, row.config or {})
        _provider_cache_key = cache_key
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
    provider_id = active_llm_provider_id()
    config: dict = {}
    if db is not None:
        row = require_enabled(db, provider_id, "llm", _DISABLED_MESSAGE)
        config = row.config or {}
    return _build_provider(provider_id, config)
