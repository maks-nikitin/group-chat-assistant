import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from chat_assistant.settings import Settings


@pytest.fixture(autouse=True)
def isolate_settings_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in os.environ.copy():
        if name.upper().startswith("ASSISTANT_"):
            monkeypatch.delenv(name)


def test_settings_from_example_without_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    (tmp_path / ".env").write_bytes(example.read_bytes())
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.log_level == "INFO"
    assert settings.request_timeout_seconds == 10
    assert settings.telegram_bot_token is None
    assert settings.llm_api_key is None
    assert settings.llm_model == "meta/muse-ember-1.1:free"
    assert str(settings.llm_base_url) == "https://openrouter.ai/api/v1"


def test_environment_overrides_dotenv_and_secrets_are_masked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "ASSISTANT_LOG_LEVEL=DEBUG\nASSISTANT_LLM_API_KEY=test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ASSISTANT_LOG_LEVEL", "WARNING")

    settings = Settings(_env_file=dotenv)

    assert settings.log_level == "WARNING"
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "test-key"
    assert "test-key" not in repr(settings)


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "inf"])
def test_invalid_timeout_is_rejected(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ASSISTANT_REQUEST_TIMEOUT_SECONDS", value)

    with pytest.raises(ValidationError, match="request_timeout_seconds"):
        Settings(_env_file=None)


def test_google_key_loaded_from_dotenv_and_masked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    dotenv = tmp_path / ".env"
    dotenv.write_text("GEMINI_API_KEY=synthetic-google-key\nASSISTANT_LLM_PROVIDER=gemini\n")
    settings = Settings(_env_file=dotenv)
    assert settings.llm_provider == "gemini"
    assert settings.gemini_api_key.get_secret_value() == "synthetic-google-key"
    assert "synthetic-google-key" not in repr(settings) and settings.llm_api_key is None
