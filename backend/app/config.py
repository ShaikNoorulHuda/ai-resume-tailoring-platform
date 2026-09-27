import logging

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./career_intel.db"
    UPLOAD_DIR: str = "./uploads"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    ENV: str = "development"
    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-haiku-4-5-20251001"
    # A local Ollama server (https://ollama.com) -- no API key, no per-token
    # cost, runs entirely on the user's own machine. OLLAMA_MODEL must
    # already be pulled there (`ollama pull <model>`); this app never pulls
    # one itself.
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b"
    # Ollama's own default (0.8) is tuned for chat, not for rule-following
    # JSON output: at 0.8 a 7B model dropped 6-13 skills per tailoring run
    # and wrote banned job-description words far more often than at 0.2.
    OLLAMA_TEMPERATURE: float = 0.2
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
    # Off by default, never set outside an explicit E2E run (Playwright's
    # webServer config sets it only for the backend process it starts) --
    # swaps get_job_provider/get_llm_provider to app/core/fake_providers.py
    # so E2E doesn't hit real Adzuna/Anthropic APIs.
    E2E_FAKE_PROVIDERS: bool = False
    # "anthropic" (default, real) | "demo" (offline, no API key -- see
    # app/core/demo_providers.py) | "ollama" (a local Ollama server -- see
    # app/core/llm_provider.OllamaProvider). Each an ADDITION alongside the
    # real provider, never a replacement: the real AnthropicProvider path is
    # unchanged and still selected by default. Independent of
    # E2E_FAKE_PROVIDERS, which exists purely for Playwright's own
    # in-process test doubles -- this is for a human running the app
    # locally with no Anthropic key at all.
    AI_PROVIDER: str = "anthropic"
    # "adzuna" (default, real) | "demo" (offline, no API credentials --
    # see app/core/demo_providers.py). Same additive relationship to
    # AdzunaProvider that AI_PROVIDER has to AnthropicProvider.
    JOB_PROVIDER: str = "adzuna"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def DEMO_MODE(self) -> bool:
        """True when EITHER provider is running the offline demo
        implementation -- the one flag the frontend/admin UI needs to show
        a "DEMO MODE" indicator, without having to know about
        AI_PROVIDER/JOB_PROVIDER individually. AI_PROVIDER=="ollama" does
        NOT set this -- Ollama is a real, working local model, not a stub;
        see demo_status()'s ai_provider field for surfacing that instead."""
        return self.AI_PROVIDER == "demo" or self.JOB_PROVIDER == "demo"


settings = Settings()

if len(settings.JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters long")

# A missing key here doesn't crash the app -- an admin may have
# deliberately disabled that provider via provider_settings (require_enabled
# already 503s cleanly per-request for that case, see
# app/core/provider_settings.py), and hard-failing startup would break that
# legitimate deployment. This only makes the OPERATOR MISTAKE case (a key
# was simply forgotten) visible at deploy time instead of silently
# surfacing as a confusing auth error the first time a real user hits an
# AI/job-search feature. Skipped in development and in an explicit E2E run
# (E2E_FAKE_PROVIDERS), where running without real keys is expected.
if settings.ENV != "development" and not settings.E2E_FAKE_PROVIDERS:
    if settings.AI_PROVIDER not in ("demo", "ollama") and not settings.ANTHROPIC_API_KEY:
        logger.warning(
            "ANTHROPIC_API_KEY is not set -- AI features (JD analysis, matching, tailoring, "
            "target-career-fit) will fail at first use unless an admin has deliberately "
            "disabled the anthropic provider. Set AI_PROVIDER=demo (or ollama, with a local "
            "server running) to run without a key instead."
        )
    if settings.JOB_PROVIDER != "demo" and (not settings.ADZUNA_APP_ID or not settings.ADZUNA_APP_KEY):
        logger.warning(
            "ADZUNA_APP_ID/ADZUNA_APP_KEY are not set -- native job search will fail at "
            "first use unless an admin has deliberately disabled the adzuna provider. "
            "Set JOB_PROVIDER=demo to run fully offline instead."
        )
