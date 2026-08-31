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
