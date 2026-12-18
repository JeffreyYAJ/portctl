from pathlib import Path

from portctl.models import EnvConfig
from portctl.services.env_check import check_environment


def test_environment_check_reports_statuses_without_retaining_values(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        "PRESENT=template\nEMPTY=template\nMISSING=template\nDUPLICATED=template\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "PRESENT=super-secret\nEMPTY=\nDUPLICATED=one\nDUPLICATED=two\n",
        encoding="utf-8",
    )

    result = check_environment(tmp_path, EnvConfig())

    assert [(item.key, item.status) for item in result.keys] == [
        ("PRESENT", "OK"),
        ("EMPTY", "EMPTY"),
        ("MISSING", "MISSING"),
        ("DUPLICATED", "OK"),
    ]
    assert result.duplicate_keys == ("DUPLICATED",)
    assert not result.ok
    assert "super-secret" not in repr(result)
    assert "template" not in repr(result)


def test_missing_env_files_are_actionable_errors(tmp_path: Path) -> None:
    result = check_environment(tmp_path, EnvConfig(required_keys=["TOKEN"]))

    assert result.errors == (
        "Modèle d'environnement absent : .env.example.",
        "Fichier d'environnement absent : .env.",
    )
    assert result.keys[0].status == "MISSING"
    assert not result.ok
