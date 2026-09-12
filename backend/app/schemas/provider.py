from pydantic import BaseModel, model_validator


class AdminProviderUpdate(BaseModel):
    enabled: bool | None = None
    model: str | None = None
    temperature: float | None = None
    max_tokens_cap: int | None = None
    retry_count: int | None = None
    timeout_seconds: float | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self):
        if all(
            v is None
            for v in (
                self.enabled,
                self.model,
                self.temperature,
                self.max_tokens_cap,
                self.retry_count,
                self.timeout_seconds,
            )
        ):
            raise ValueError("At least one field must be provided")
        return self


class ProviderStats(BaseModel):
    id: str
    kind: str
    enabled: bool
    connected: bool
    config: dict | None
    request_count_24h: int
    error_count_24h: int
    last_success_at: str | None
    last_error: str | None
    last_error_at: str | None
