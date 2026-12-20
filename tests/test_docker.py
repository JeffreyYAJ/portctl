import json
import subprocess
from pathlib import Path

import pytest

from portctl.models import ComposeConfig
from portctl.services import docker
from portctl.services.docker import DockerError


def _compose_fixture(tmp_path: Path) -> ComposeConfig:
    (tmp_path / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    return ComposeConfig(file="compose.yaml", services=["api"])


def test_compose_up_uses_argument_list_and_declared_services(tmp_path: Path, monkeypatch) -> None:
    config = _compose_fixture(tmp_path)
    calls: list[list[str]] = []
    monkeypatch.setattr(docker.shutil, "which", lambda _: "/usr/bin/docker")

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(docker.subprocess, "run", fake_run)

    docker.compose_up(tmp_path, config)

    assert calls[-1][-3:] == ["up", "-d", "api"]
    assert calls[-1][0:2] == ["/usr/bin/docker", "compose"]


def test_compose_status_parses_json_lines(tmp_path: Path, monkeypatch) -> None:
    config = _compose_fixture(tmp_path)
    status_line = json.dumps({"Service": "api", "State": "running", "Health": "healthy"})
    monkeypatch.setattr(docker.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        docker.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout=status_line + "\n", stderr=""),
    )

    status = docker.compose_status(tmp_path, config)

    assert status[0].name == "api"
    assert status[0].state == "running"
    assert status[0].health == "healthy"


def test_daemon_error_is_actionable_without_raw_stderr(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(docker.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        docker.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, stdout="", stderr="Cannot connect to the Docker daemon"),
    )
    monkeypatch.setattr(docker.platform, "system", lambda: "Linux")

    with pytest.raises(DockerError, match="sudo systemctl start docker"):
        docker.check_daemon()


def test_missing_compose_file_has_safe_error(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(docker.shutil, "which", lambda _: "/usr/bin/docker")

    with pytest.raises(DockerError, match="Fichier Compose absent"):
        docker.compose_up(tmp_path, ComposeConfig(file="missing.yaml"))


def test_compose_rejects_path_outside_project_before_running_docker(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        docker.shutil,
        "which",
        lambda _: pytest.fail("Docker ne doit pas être lancé pour un chemin refusé"),
    )

    with pytest.raises(DockerError, match="dossier du projet"):
        docker.compose_up(tmp_path, ComposeConfig(file="../outside-compose.yaml"))
