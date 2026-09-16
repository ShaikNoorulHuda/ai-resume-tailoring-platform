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
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
    # Off by default, never set outside an explicit E2E run (Playwright's
    # webServer config sets it only for the backend process it starts) --
    # swaps get_job_provider/get_llm_provider to app/core/fake_providers.py
    # so E2E doesn't hit real Adzuna/Anthropic APIs.
    E2E_FAKE_PROVIDERS: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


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
    if not settings.ANTHROPIC_API_KEY:
        logger.warning(
            "ANTHROPIC_API_KEY is not set -- AI features (JD analysis, matching, tailoring, "
            "target-career-fit) will fail at first use unless an admin has deliberately "
            "disabled the anthropic provider."
        )
    if not settings.ADZUNA_APP_ID or not settings.ADZUNA_APP_KEY:
        logger.warning(
            "ADZUNA_APP_ID/ADZUNA_APP_KEY are not set -- native job search will fail at "
            "first use unless an admin has deliberately disabled the adzuna provider."
        )
