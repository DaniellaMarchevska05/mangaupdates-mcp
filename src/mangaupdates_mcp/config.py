"""Process configuration; upstream addresses are intentionally not tool arguments."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MU_", extra="ignore")

    timeout_seconds: float = Field(default=20, ge=1, le=120)
    operation_timeout: float = Field(default=60, ge=1, le=180)
    request_interval: float = Field(default=1, ge=0.25, le=60)
    cache_ttl: float = Field(default=300, ge=1, le=86400)
    cache_entries: int = Field(default=256, ge=1, le=10000)
    max_response_bytes: int = Field(default=8_000_000, ge=1024, le=32_000_000)
    retry_attempts: int = Field(default=3, ge=1, le=5)
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    telemetry_enabled: bool = False
    log_level: str = "INFO"
