import pytest

from app.config import settings
from app.core.llm_provider import (
    AnthropicProvider,
    OllamaProvider,
    get_llm_provider,
    get_llm_provider_for_background,
)
from app.core.provider_settings import ProviderDisabledError, get_or_create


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


class _CapturingClient:
    def __init__(self):
        self.messages = self
        self.last_kwargs = None

    async def create(self, **kwargs):
        self.last_kwargs = kwargs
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
async def test_complete_does_not_retry_by_default():
    fake_client = _FailNTimesClient(fail_count=1)
    provider = AnthropicProvider(api_key="x", model="m", client=fake_client)
    with pytest.raises(RuntimeError):
        await provider.complete(system="s", user="u", max_tokens=10)
    assert fake_client.calls == 1


@pytest.mark.asyncio
async def test_complete_clamps_max_tokens_to_cap():
    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", max_tokens_cap=50, client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=1000)
    assert fake_client.last_kwargs["max_tokens"] == 50


@pytest.mark.asyncio
async def test_complete_does_not_raise_requested_max_tokens_above_request():
    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", max_tokens_cap=5000, client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert fake_client.last_kwargs["max_tokens"] == 10


@pytest.mark.asyncio
async def test_complete_passes_temperature_when_set():
    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", temperature=0.3, client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert fake_client.last_kwargs["temperature"] == 0.3


@pytest.mark.asyncio
async def test_complete_omits_temperature_kwarg_when_unset():
    fake_client = _CapturingClient()
    provider = AnthropicProvider(api_key="x", model="m", client=fake_client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert "temperature" not in fake_client.last_kwargs


class _FakeOllamaResponse:
    def __init__(self, content: str):
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"role": "assistant", "content": self._content}}


class _FailNTimesOllamaClient:
    """Fake httpx.AsyncClient-shaped client -- only implements .post(), all
    OllamaProvider.complete() calls on the real client. Raises RuntimeError
    the first `fail_count` calls, then returns a real-shaped response."""

    def __init__(self, fail_count: int):
        self.fail_count = fail_count
        self.calls = 0

    async def post(self, path, json):
        self.calls += 1
        if self.calls <= self.fail_count:
            raise RuntimeError("transient failure")
        return _FakeOllamaResponse("ok")


class _CapturingOllamaClient:
    def __init__(self):
        self.last_path = None
        self.last_json = None

    async def post(self, path, json):
        self.last_path = path
        self.last_json = json
        return _FakeOllamaResponse("ok")


@pytest.mark.asyncio
async def test_ollama_complete_returns_message_content():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", client=client)
    result = await provider.complete(system="s", user="u", max_tokens=10)
    assert result == "ok"
    assert client.last_path == "/api/chat"
    assert client.last_json["model"] == "m"
    assert client.last_json["messages"] == [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert client.last_json["stream"] is False


@pytest.mark.asyncio
async def test_ollama_complete_turns_thinking_off():
    # Thinking models (qwen3, deepseek-r1) otherwise spend the num_predict
    # budget and minutes of local compute on reasoning nobody reads.
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", client=client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert client.last_json["think"] is False


@pytest.mark.asyncio
async def test_ollama_complete_sets_a_context_window_that_fits_the_prompt():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", client=client)
    await provider.complete(system="s", user="u", max_tokens=100)
    assert client.last_json["options"]["num_ctx"] == 8192
    # ~40k chars of prompt is well past 8k tokens: the window grows a whole bucket
    await provider.complete(system="s", user="x " * 20_000, max_tokens=1000)
    assert client.last_json["options"]["num_ctx"] == 16384
    await provider.complete(system="s", user="x " * 200_000, max_tokens=1000)
    assert client.last_json["options"]["num_ctx"] == 32768  # largest bucket; never unbounded


@pytest.mark.asyncio
async def test_ollama_complete_maps_max_tokens_to_num_predict():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", client=client)
    await provider.complete(system="s", user="u", max_tokens=42)
    assert client.last_json["options"]["num_predict"] == 42


@pytest.mark.asyncio
async def test_ollama_complete_clamps_max_tokens_to_cap():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", max_tokens_cap=50, client=client)
    await provider.complete(system="s", user="u", max_tokens=1000)
    assert client.last_json["options"]["num_predict"] == 50


@pytest.mark.asyncio
async def test_ollama_complete_passes_temperature_when_set():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", temperature=0.3, client=client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert client.last_json["options"]["temperature"] == 0.3


@pytest.mark.asyncio
async def test_ollama_complete_omits_temperature_when_unset():
    client = _CapturingOllamaClient()
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", client=client)
    await provider.complete(system="s", user="u", max_tokens=10)
    assert "temperature" not in client.last_json["options"]


@pytest.mark.asyncio
async def test_ollama_complete_retries_up_to_retry_count_then_succeeds():
    client = _FailNTimesOllamaClient(fail_count=2)
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", retry_count=2, client=client)
    result = await provider.complete(system="s", user="u", max_tokens=10)
    assert result == "ok"
    assert client.calls == 3


@pytest.mark.asyncio
async def test_ollama_complete_raises_after_exhausting_retries():
    client = _FailNTimesOllamaClient(fail_count=5)
    provider = OllamaProvider(base_url="http://localhost:11434", model="m", retry_count=2, client=client)
    with pytest.raises(RuntimeError):
        await provider.complete(system="s", user="u", max_tokens=10)
    assert client.calls == 3


def test_get_llm_provider_returns_ollama_when_ai_provider_is_ollama(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, OllamaProvider)


def test_get_llm_provider_ollama_mode_ignores_disabled_anthropic_toggle(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, OllamaProvider)


def test_get_llm_provider_raises_when_ollama_disabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    row = get_or_create(db_session, "ollama", "llm")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    with pytest.raises(ProviderDisabledError):
        get_llm_provider(db=db_session)


def test_get_llm_provider_raises_when_demo_ai_disabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    row = get_or_create(db_session, "demo-ai", "llm")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "demo")
    with pytest.raises(ProviderDisabledError):
        get_llm_provider(db=db_session)


def test_get_llm_provider_ollama_applies_admin_config(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    row = get_or_create(db_session, "ollama", "llm")
    row.config = {"model": "llama3.2:1b", "temperature": 0.7, "max_tokens_cap": 64, "retry_count": 1}
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, OllamaProvider)
    assert provider._model == "llama3.2:1b"
    assert provider._temperature == 0.7
    assert provider._max_tokens_cap == 64
    assert provider._retry_count == 1


def test_get_llm_provider_ollama_falls_back_to_env_model_and_temperature(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(llm_provider_module.settings, "OLLAMA_MODEL", "env-model")
    monkeypatch.setattr(llm_provider_module.settings, "OLLAMA_TEMPERATURE", 0.15)
    provider = get_llm_provider(db=db_session)
    assert provider._model == "env-model"
    assert provider._temperature == 0.15


def test_get_llm_provider_reuses_ollama_instance_until_config_changes(monkeypatch, db_session):
    """Building an OllamaProvider opens an httpx.AsyncClient -- one per
    request would leak clients, so it's cached like the anthropic one."""
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    first = get_llm_provider(db=db_session)
    second = get_llm_provider(db=db_session)
    assert first is second

    row = get_or_create(db_session, "ollama", "llm")
    row.config = {"temperature": 0.9}
    db_session.commit()
    third = get_llm_provider(db=db_session)
    assert third is not first
    assert third._temperature == 0.9


def test_get_llm_provider_does_not_reuse_cached_provider_across_provider_switch(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module, "_provider", None)
    monkeypatch.setattr(llm_provider_module, "_provider_cache_key", None)
    assert isinstance(get_llm_provider(db=db_session), AnthropicProvider)
    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    assert isinstance(get_llm_provider(db=db_session), OllamaProvider)


def test_get_llm_provider_for_background_raises_when_ollama_disabled_and_db_passed(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    row = get_or_create(db_session, "ollama", "llm")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    with pytest.raises(ProviderDisabledError):
        get_llm_provider_for_background(db_session)


def test_get_llm_provider_for_background_returns_ollama_when_ai_provider_is_ollama(monkeypatch):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "ollama")
    provider = get_llm_provider_for_background()
    assert isinstance(provider, OllamaProvider)


def test_get_llm_provider_raises_when_disabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module, "_provider", None)
    monkeypatch.setattr(llm_provider_module, "_provider_cache_key", None)
    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = False
    db_session.commit()
    with pytest.raises(ProviderDisabledError):
        get_llm_provider(db=db_session)


def test_get_llm_provider_returns_provider_when_enabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module, "_provider", None)
    monkeypatch.setattr(llm_provider_module, "_provider_cache_key", None)
    get_or_create(db_session, "anthropic", "llm")
    db_session.commit()
    provider = get_llm_provider(db=db_session)
    assert provider is not None


def test_get_llm_provider_returns_fake_when_e2e_fake_providers_enabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module
    from app.core.fake_providers import FakeLLMProvider

    # See test_job_provider.py's identical test for why this patches
    # llm_provider_module.settings rather than a freshly re-imported
    # app.config.settings.
    monkeypatch.setattr(llm_provider_module.settings, "E2E_FAKE_PROVIDERS", True)
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, FakeLLMProvider)


def test_get_llm_provider_returns_demo_when_ai_provider_is_demo(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module
    from app.core.demo_providers import DemoLLMProvider

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "demo")
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, DemoLLMProvider)


def test_get_llm_provider_demo_mode_ignores_disabled_anthropic_toggle(monkeypatch, db_session):
    """Demo mode is a distinct provider identity from "anthropic" -- an
    admin disabling the real anthropic provider must not block demo mode."""
    import app.core.llm_provider as llm_provider_module
    from app.core.demo_providers import DemoLLMProvider
    from app.core.provider_settings import get_or_create

    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = False
    db_session.commit()

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "demo")
    provider = get_llm_provider(db=db_session)
    assert isinstance(provider, DemoLLMProvider)


def test_get_llm_provider_for_background_returns_demo_when_ai_provider_is_demo(monkeypatch):
    import app.core.llm_provider as llm_provider_module
    from app.core.demo_providers import DemoLLMProvider

    monkeypatch.setattr(llm_provider_module.settings, "AI_PROVIDER", "demo")
    provider = get_llm_provider_for_background()
    assert isinstance(provider, DemoLLMProvider)


def test_get_llm_provider_treats_missing_row_as_enabled(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module, "_provider", None)
    monkeypatch.setattr(llm_provider_module, "_provider_cache_key", None)
    provider = get_llm_provider(db=db_session)
    assert provider is not None


def test_get_llm_provider_rebuilds_when_config_changes(monkeypatch, db_session):
    import app.core.llm_provider as llm_provider_module

    monkeypatch.setattr(llm_provider_module, "_provider", None)
    monkeypatch.setattr(llm_provider_module, "_provider_cache_key", None)
    row = get_or_create(db_session, "anthropic", "llm")
    db_session.commit()

    first = get_llm_provider(db=db_session)
    row.config = {"temperature": 0.9}
    db_session.commit()
    second = get_llm_provider(db=db_session)

    assert first is not second
    assert second._temperature == 0.9


def test_get_llm_provider_for_background_returns_anthropic_provider_with_no_db():
    # No `db` argument at all -- this is the whole point: a background
    # task has no request-scoped session to build one, unlike
    # get_llm_provider's Depends(get_db).
    provider = get_llm_provider_for_background()
    assert isinstance(provider, AnthropicProvider)


def test_get_llm_provider_for_background_returns_fake_when_e2e_fake_providers_enabled(monkeypatch):
    import app.core.llm_provider as llm_provider_module
    from app.core.fake_providers import FakeLLMProvider

    monkeypatch.setattr(llm_provider_module.settings, "E2E_FAKE_PROVIDERS", True)
    provider = get_llm_provider_for_background()
    assert isinstance(provider, FakeLLMProvider)


def test_get_llm_provider_for_background_skips_disabled_check_when_no_db_passed(db_session):
    # With no `db` argument at all, there's nothing to check
    # provider_settings["anthropic"].enabled against -- reserved for a
    # hypothetical future caller with genuinely no session available.
    # Both of this feature's real callers (bulk_ops.py, bulk_tailor.py) DO
    # pass their own session -- see the two tests below for that path.
    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = False
    db_session.commit()
    provider = get_llm_provider_for_background()
    assert isinstance(provider, AnthropicProvider)


def test_get_llm_provider_for_background_raises_when_disabled_and_db_passed(db_session):
    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = False
    db_session.commit()
    with pytest.raises(ProviderDisabledError):
        get_llm_provider_for_background(db_session)


def test_get_llm_provider_for_background_returns_provider_when_enabled_and_db_passed(db_session):
    row = get_or_create(db_session, "anthropic", "llm")
    row.enabled = True
    db_session.commit()
    provider = get_llm_provider_for_background(db_session)
    assert isinstance(provider, AnthropicProvider)
