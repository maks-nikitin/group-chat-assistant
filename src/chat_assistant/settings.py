from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

FREE_MODEL = "meta/muse-ember-1.1:free"
OPENROUTER_URL = "https://openrouter.ai/api/v1"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ASSISTANT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    log_level: LogLevel = "INFO"
    request_timeout_seconds: float = Field(10, gt=0, allow_inf_nan=False)
    telegram_bot_token: SecretStr | None = None
    sqlite_path: Path = Path("assistant.sqlite3")
    max_external_requests: int = Field(4, gt=0)
    llm_provider: Literal["openrouter", "gemini"] = "openrouter"
    gemini_api_key: SecretStr | None = Field(None, validation_alias="GEMINI_API_KEY")
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_base_url: HttpUrl | None = None
    llm_max_tokens: int = Field(512, gt=0)
    network_timeout_seconds: float = Field(10, gt=0, allow_inf_nan=False)
    llm_enabled: bool = True
    weather_enabled: bool = True
    rate_enabled: bool = True
