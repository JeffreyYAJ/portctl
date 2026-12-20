from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from portctl.config import ConfigError, resolve_project_path
from portctl.models import ComposeConfig


class DockerError(Exception):
    """Safe, actionable Docker integration error."""


@dataclass(frozen=True)
class ContainerStatus:
    name: str
    state: str
    health: str
    ports: str


def _docker_command() -> str:
    executable = shutil.which("docker")
    if executable is None:
        raise DockerError("Docker CLI est absent. Installe Docker Engine ou Docker Desktop, puis réessaie.")
    return executable


def _run(args: list[str], *, cwd: Path, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise DockerError("La commande Docker a dépassé le délai autorisé.") from exc
    except OSError as exc:
        raise DockerError("Impossible de lancer Docker. Vérifie son installation et ses permissions.") from exc
    if result.returncode != 0:
        raise DockerError(_docker_failure_message(result.stderr))
    return result


def _docker_failure_message(stderr: str) -> str:
    message = stderr.lower()
    if any(fragment in message for fragment in ("cannot connect to the docker daemon", "is the docker daemon running", "error during connect")):
        if platform.system() == "Linux":
            return "Le démon Docker ne répond pas. Démarre-le avec `sudo systemctl start docker`, puis relance la commande."
        return "Le démon Docker ne répond pas. Démarre Docker Desktop, puis relance la commande."
    if "permission denied" in message:
        return "Accès au démon Docker refusé. Vérifie les droits du socket Docker ou ajoute ton utilisateur au groupe docker."
    return "La commande Docker a échoué. Vérifie le fichier Compose et relance avec `docker compose config` pour diagnostiquer sa configuration."


def check_daemon() -> None:
    docker = _docker_command()
    _run([docker, "info", "--format", "{{.ServerVersion}}"], cwd=Path.cwd())


def _compose_args(config: ComposeConfig, action: list[str], root: Path) -> list[str]:
    try:
        compose_file = resolve_project_path(root, config.file, "compose.file")
    except ConfigError as exc:
        raise DockerError(str(exc)) from None
    if not compose_file.is_file():
        raise DockerError(f"Fichier Compose absent : {config.file}. Corrige compose.file dans portctl.yaml.")
    return [_docker_command(), "compose", "-f", str(compose_file), *action]


def _check_compose_plugin(root: Path, config: ComposeConfig) -> None:
    _run(_compose_args(config, ["version"], root), cwd=root)


def compose_up(root: Path, config: ComposeConfig) -> None:
    _check_compose_plugin(root, config)
    _run(_compose_args(config, ["up", "-d", *config.services], root), cwd=root, timeout=300)


def compose_down(root: Path, config: ComposeConfig) -> None:
    _check_compose_plugin(root, config)
    _run(_compose_args(config, ["down"], root), cwd=root, timeout=300)


def compose_restart(root: Path, config: ComposeConfig, service: str | None = None) -> None:
    _check_compose_plugin(root, config)
    services = [service] if service else config.services
    _run(_compose_args(config, ["restart", *services], root), cwd=root, timeout=180)


def compose_status(root: Path, config: ComposeConfig) -> list[ContainerStatus]:
    _check_compose_plugin(root, config)
    result = _run(_compose_args(config, ["ps", "--format", "json"], root), cwd=root)
    containers: list[ContainerStatus] = []
    for line in result.stdout.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DockerError("Docker Compose a retourné un statut illisible.") from exc
        if not isinstance(item, dict):
            continue
        containers.append(
            ContainerStatus(
                name=str(item.get("Service") or item.get("Name") or "service inconnu"),
                state=str(item.get("State") or "unknown"),
                health=str(item.get("Health") or ""),
                ports=str(item.get("Publishers") or ""),
            )
        )
    return containers


def compose_logs(root: Path, config: ComposeConfig, service: str | None = None) -> IO[str] | subprocess.Popen[str]:
    """Start a log-follow process. Callers must terminate it when leaving the view."""
    args = _compose_args(config, ["logs", "--follow", "--tail", "100", *( [service] if service else config.services)], root)
    try:
        return subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except OSError as exc:
        raise DockerError("Impossible de suivre les logs Docker. Vérifie que Docker est installé.") from exc
