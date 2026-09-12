from pydantic import BaseModel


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
