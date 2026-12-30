import json
from pathlib import Path

from portctl.services.env_check import redact_environment_values


def test_redacts_dotenv_values_from_displayed_logs(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text('API_TOKEN="ultra-secret-token"\nEMPTY=\n', encoding="utf-8")

    sanitized = redact_environment_values("request had ultra-secret-token and EMPTY=", env_path)

    assert sanitized == "request had [REDACTED] and EMPTY="
    assert "ultra-secret-token" not in sanitized


def test_redacts_json_escaped_dotenv_values(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text('API_TOKEN="secret\\"value"\n', encoding="utf-8")

    sanitized = redact_environment_values(json.dumps({"token": 'secret"value'}), env_path)

    assert "secret" not in sanitized


def test_redacts_repeated_dotenv_values_from_displayed_logs(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("API_TOKEN=repeated-secret\n", encoding="utf-8")

    sanitized = redact_environment_values(
        "repeated-secret | repeated-secret | safe-text",
        env_path,
    )

    assert sanitized == "[REDACTED] | [REDACTED] | safe-text"
    assert "repeated-secret" not in sanitized


def test_masks_logs_when_env_cannot_be_read(tmp_path: Path) -> None:
    sanitized = redact_environment_values("untrusted output", tmp_path / ".env")

    assert sanitized == "[logs masqués : impossible de vérifier les valeurs sensibles]"
