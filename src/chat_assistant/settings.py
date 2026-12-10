from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_base_url: HttpUrl | None = None
