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
