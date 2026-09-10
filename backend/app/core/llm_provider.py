from abc import ABC, abstractmethod
from datetime import datetime

from anthropic import AsyncAnthropic
from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.core.provider_settings import get_or_create
from app.database import get_db


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        """Returns the model's text response for a single-turn completion."""
        raise NotImplementedError


class ProviderDisabledError(Exception):
    """Raised by get_llm_provider (not AnthropicProvider.complete) when an
    admin has disabled the LLM provider. A standalone class, not shared
    with app.core.job_provider.ProviderDisabledError — LLMProvider and
    JobProvider are unrelated hierarchies and each module's errors are
    self-contained, matching the existing JobProviderError/no-equivalent
    asymmetry already in this repo."""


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
        for _ in range(self._retry_count + 1):
            try:
                response = await self._client.messages.create(**kwargs)
                return response.content[0].text
            except Exception as exc:  # noqa: BLE001 -- re-raised verbatim once retries are exhausted
                last_exc = exc
        assert last_exc is not None
        raise last_exc


_provider: LLMProvider | None = None
_provider_config_updated_at: datetime | None = None


def get_llm_provider(db: Session = Depends(get_db)) -> LLMProvider:
    """FastAPI dependency — routes take `Depends(get_llm_provider)` rather
    than constructing a provider directly, so tests can override it with a
    fake, the same way `get_storage`/`get_db` are overridden.

    Checks provider_settings["anthropic"].enabled on every call and raises
    ProviderDisabledError when an admin has turned the provider off. The
    singleton is rebuilt whenever the DB config's updated_at is newer than
    what the cached instance was built from — the one place the
    "lazy singleton, built once" pattern has to change, since admin edits
    to model/temperature/max_tokens_cap/retry_count/timeout_seconds must
    take effect without a process restart. The get_or_create() self-heal
    is committed immediately in isolation (same convention as
    record_event/_upsert_one) since it's the only pending change here."""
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
