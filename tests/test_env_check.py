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


def test_environment_check_rejects_path_outside_project(tmp_path: Path) -> None:
    outside_env = tmp_path.parent / f"{tmp_path.name}-outside.env"
    outside_env.write_text("TOKEN=must-not-read\n", encoding="utf-8")

    try:
        result = check_environment(tmp_path, EnvConfig(file=str(outside_env)))
    finally:
        outside_env.unlink(missing_ok=True)

    assert not result.ok
    assert result.errors == ("« env.file » doit rester dans le dossier du projet.",)
    assert "must-not-read" not in repr(result)


def test_environment_check_reports_malformed_lines_without_values(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (tmp_path / ".env").write_text(
        'TOKEN=local\nBROKEN="malformed-super-secret\n',
        encoding="utf-8",
    )

    result = check_environment(tmp_path, EnvConfig())

    assert result.keys[0].status == "OK"
    assert result.errors == ("Fichier d'environnement .env mal formé (ligne 2).",)
    assert "malformed-super-secret" not in repr(result)
    assert not result.ok


def test_environment_check_reports_malformed_template_without_values(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text('BROKEN="template-super-secret\n', encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=local\n", encoding="utf-8")

    result = check_environment(tmp_path, EnvConfig())

    assert result.errors == ("Modèle d'environnement .env.example mal formé (ligne 1).",)
    assert "template-super-secret" not in repr(result)
    assert not result.ok


def test_environment_check_detects_duplicates_in_template_and_env(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=template-one\nTOKEN=template-two\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=local-one\nTOKEN=local-two\n", encoding="utf-8")

    result = check_environment(tmp_path, EnvConfig())

    assert result.duplicate_keys == ("TOKEN",)
    assert "template-one" not in repr(result)
    assert "local-one" not in repr(result)
    assert not result.ok


def test_environment_check_reports_unreadable_env_without_low_level_details(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    env_path.write_text("TOKEN=do-not-leak\n", encoding="utf-8")
    original_open = Path.open

    def deny_env_read(path: Path, *args, **kwargs):
        if path == env_path:
            raise PermissionError("private-permission-detail")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_env_read)

    result = check_environment(tmp_path, EnvConfig())

    assert result.errors == ("Impossible de lire .env.",)
    assert "private-permission-detail" not in repr(result)
    assert "do-not-leak" not in repr(result)
    assert not result.ok


def test_environment_check_reports_unreadable_template_without_low_level_details(
    tmp_path: Path, monkeypatch
) -> None:
    template_path = tmp_path / ".env.example"
    template_path.write_text("TOKEN=template-secret\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=local\n", encoding="utf-8")
    original_open = Path.open

    def deny_template_read(path: Path, *args, **kwargs):
        if path == template_path:
            raise PermissionError("private-permission-detail")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_template_read)

    result = check_environment(tmp_path, EnvConfig())

    assert result.errors == ("Impossible de lire le modèle .env.example.",)
    assert "private-permission-detail" not in repr(result)
    assert "template-secret" not in repr(result)
    assert not result.ok


def test_environment_check_reports_invalid_utf8_without_bytes(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (tmp_path / ".env").write_bytes(b"TOKEN=valid\nBROKEN=\xff\n")

    result = check_environment(tmp_path, EnvConfig())

    assert result.errors == ("Impossible de lire .env.",)
    assert "\\xff" not in repr(result)
    assert not result.ok
