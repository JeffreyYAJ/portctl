from pathlib import Path

from typer.testing import CliRunner

from portctl.cli import app

runner = CliRunner()


def test_init_generates_manifest_from_current_directory(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=do-not-show\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0
    assert "Manifeste créé : portctl.yaml" in result.stdout
    manifest = (tmp_path / "portctl.yaml").read_text(encoding="utf-8")
    assert "TOKEN" in manifest
    assert "do-not-show" not in manifest


def test_init_requires_force_to_replace_existing_manifest(tmp_path: Path, monkeypatch) -> None:
    manifest = tmp_path / "portctl.yaml"
    manifest.write_text("project: existing\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 1
    assert "--force" in result.stdout
    assert "existing" in manifest.read_text(encoding="utf-8")


def test_help_lists_init_command() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "init" in result.stdout
