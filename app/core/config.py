"""Environment settings contain infrastructure secrets only, not user categories."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1, le=20 * 1024 * 1024)
    gemini_timeout_ms: int = Field(default=30_000, ge=1000, le=120_000)
    service_api_key: str = Field(default="", repr=False)
    chat_public_key: str = Field(default="", repr=False)
    chat_next_public_key: str = Field(default="", repr=False)
    chat_redis_url: str = Field(default="", repr=False)
    chat_bank_url: str = ""
    chat_ca: str = ""
    chat_cert: str = ""
    chat_key: str = ""
    chat_user_rpm: int = Field(60, ge=1, le=1000)
    chat_session_rpm: int = Field(30, ge=1, le=1000)
    sms_enabled: bool = False
    receipt_uploads_approved: bool = False
    requests_per_minute: int = Field(60, ge=1, le=5000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
