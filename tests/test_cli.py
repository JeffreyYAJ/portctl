from pathlib import Path

import pytest
from typer.testing import CliRunner

from portctl import cli as cli_module
from portctl.cli import app
from portctl.services.ports import PortInspectionError, PortOccupant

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


@pytest.mark.parametrize(
    ("command", "manifest_text"),
    [
        ("check", "project: sample\nenv:\n  file: ../outside.env\n"),
        ("up", "project: sample\ncompose:\n  file: ../outside-compose.yaml\n"),
        ("down", "project: sample\ncompose:\n  file: ../outside-compose.yaml\n"),
    ],
)
def test_project_commands_reject_external_manifest_paths_before_actions(
    tmp_path: Path, monkeypatch, command: str, manifest_text: str
) -> None:
    (tmp_path / "portctl.yaml").write_text(manifest_text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    def unexpected_call(*args, **kwargs):
        pytest.fail("Une action de service a été appelée malgré le chemin invalide")

    monkeypatch.setattr(cli_module, "check_environment", unexpected_call)
    monkeypatch.setattr(cli_module, "inspect_port", unexpected_call)
    monkeypatch.setattr(cli_module, "check_daemon", unexpected_call)
    monkeypatch.setattr(cli_module, "compose_up", unexpected_call)
    monkeypatch.setattr(cli_module, "compose_down", unexpected_call)
    monkeypatch.setattr(cli_module, "stop_tunnels", unexpected_call)
    monkeypatch.setattr(cli_module, "PortctlTui", unexpected_call)

    result = runner.invoke(app, [command])

    assert result.exit_code == 1
    output = " ".join(result.stdout.split())
    assert "dossier du projet" in output


def test_free_reinspects_port_after_confirmation_and_refuses_replaced_process(monkeypatch) -> None:
    inspections = iter(
        [
            [PortOccupant(port=8080, pid=4321, process="python")],
            [PortOccupant(port=8080, pid=9876, process="other")],
        ]
    )
    terminated: list[int] = []
    monkeypatch.setattr(cli_module, "inspect_port", lambda port: next(inspections))
    monkeypatch.setattr(cli_module, "process_identity", lambda pid: "original-instance")
    monkeypatch.setattr(cli_module, "terminate_process", lambda pid, **kwargs: terminated.append(pid))

    result = runner.invoke(app, ["free", "8080"], input="y\n")

    assert result.exit_code == 0
    assert "a changé" in result.stdout
    assert terminated == []


def test_free_refuses_when_process_identity_is_unavailable(monkeypatch) -> None:
    occupant = PortOccupant(port=8080, pid=4321, process="python")
    terminated: list[int] = []
    monkeypatch.setattr(cli_module, "inspect_port", lambda port: [occupant])
    monkeypatch.setattr(cli_module, "process_identity", lambda pid: None)
    monkeypatch.setattr(cli_module, "terminate_process", lambda pid, **kwargs: terminated.append(pid))
    monkeypatch.setattr(
        cli_module.typer,
        "confirm",
        lambda *args, **kwargs: pytest.fail("La confirmation ne doit pas être demandée sans identité fiable"),
    )

    result = runner.invoke(app, ["free", "8080"])

    assert result.exit_code == 0
    assert "non vérifiable" in result.stdout
    assert terminated == []


def test_free_signals_only_after_port_and_identity_still_match(monkeypatch) -> None:
    occupant = PortOccupant(port=8080, pid=4321, process="python")
    inspections = iter(([occupant], [occupant]))
    terminated: list[tuple[int, str | None]] = []
    monkeypatch.setattr(cli_module, "inspect_port", lambda port: next(inspections))
    monkeypatch.setattr(cli_module, "process_identity", lambda pid: "same-instance")
    monkeypatch.setattr(
        cli_module,
        "terminate_process",
        lambda pid, expected_identity=None: terminated.append((pid, expected_identity)),
    )

    result = runner.invoke(app, ["free", "8080"], input="y\n")

    assert result.exit_code == 0
    assert terminated == [(4321, "same-instance")]


def test_check_returns_failure_when_port_inspection_fails(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=local\n", encoding="utf-8")
    (tmp_path / "portctl.yaml").write_text(
        "project: sample\nports:\n  - name: API\n    port: 8080\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli_module, "inspect_port", lambda port: (_ for _ in ()).throw(PortInspectionError("ss failed")))
    monkeypatch.setattr(cli_module, "check_daemon", lambda: None)

    result = runner.invoke(app, ["check"])

    assert result.exit_code == 1
    assert "ss failed" in result.stdout


def test_check_reports_malformed_dotenv_without_leaking_values(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (tmp_path / ".env").write_text('TOKEN=local\nBROKEN="cli-super-secret\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli_module, "check_daemon", lambda: None)

    result = runner.invoke(app, ["check"])

    assert result.exit_code == 1
    assert "mal formé (ligne 2)" in " ".join(result.stdout.split())
    assert "cli-super-secret" not in result.stdout
