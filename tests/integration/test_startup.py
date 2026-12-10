import os
import subprocess
import sys
from pathlib import Path


def run_startup(
    directory: Path, **overrides: str
) -> subprocess.CompletedProcess[str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("ASSISTANT_")
    }
    return subprocess.run(
        [sys.executable, "-m", "chat_assistant.main"],
        cwd=directory,
        env=env | overrides,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_package_starts_without_dotenv_or_keys(tmp_path: Path) -> None:
    result = run_startup(tmp_path)

    assert result.returncode == 0
    assert "INFO" in result.stderr
    assert "Local startup check passed." in result.stderr


def test_log_level_filters_startup_message(tmp_path: Path) -> None:
    result = run_startup(tmp_path, ASSISTANT_LOG_LEVEL="WARNING")

    assert result.returncode == 0
    assert result.stderr == ""


def test_invalid_configuration_masks_value(tmp_path: Path) -> None:
    result = run_startup(
        tmp_path, ASSISTANT_LLM_BASE_URL="sensitive-invalid-value"
    )

    assert result.returncode == 1
    assert "Invalid configuration" in result.stderr
    assert "sensitive-invalid-value" not in result.stderr
