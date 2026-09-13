from pydantic_settings import BaseSettings, SettingsConfigDict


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
