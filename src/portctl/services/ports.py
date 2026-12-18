from __future__ import annotations

import os
import re
import signal
import subprocess
from dataclasses import dataclass


class PortInspectionError(Exception):
    """Port inspection or process-control error suitable for display."""


@dataclass(frozen=True)
class PortOccupant:
    port: int
    pid: int | None
    process: str


_SS_PID = re.compile(r"pid=(\d+)")
_SS_PROCESS = re.compile(r'users:\(\("([^\"]+)"')


def _validate_port(port: int) -> None:
    if isinstance(port, bool) or not 1 <= port <= 65535:
        raise PortInspectionError("Le port doit être compris entre 1 et 65535.")


def _inspect_with_ss(port: int) -> list[PortOccupant]:
    result = subprocess.run(
        ["ss", "-H", "-ltnp", f"sport = :{port}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    if result.returncode != 0:
        raise PortInspectionError("Impossible d'inspecter les ports avec ss.")

    occupants: list[PortOccupant] = []
    for line in result.stdout.splitlines():
        pid_match = _SS_PID.search(line)
        process_match = _SS_PROCESS.search(line)
        occupants.append(
            PortOccupant(
                port=port,
                pid=int(pid_match.group(1)) if pid_match else None,
                process=process_match.group(1) if process_match else "processus inconnu",
            )
        )
    return occupants


def _inspect_with_lsof(port: int) -> list[PortOccupant]:
    result = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    if result.returncode not in (0, 1):
        raise PortInspectionError("Impossible d'inspecter les ports avec lsof.")

    process = "processus inconnu"
    pid: int | None = None
    occupants: list[PortOccupant] = []
    for line in result.stdout.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            if pid is not None:
                occupants.append(PortOccupant(port, pid, process))
            pid = int(line[1:])
            process = "processus inconnu"
        elif line.startswith("c"):
            process = line[1:] or process
    if pid is not None:
        occupants.append(PortOccupant(port, pid, process))
    return occupants


def inspect_port(port: int) -> list[PortOccupant]:
    """Return local listening processes for a TCP port (Linux/macOS)."""
    _validate_port(port)
    try:
        return _inspect_with_ss(port)
    except FileNotFoundError:
        try:
            return _inspect_with_lsof(port)
        except FileNotFoundError as exc:
            raise PortInspectionError("Outil d'inspection absent. Installe ss (iproute2) ou lsof.") from exc
    except subprocess.TimeoutExpired as exc:
        raise PortInspectionError("L'inspection du port a dépassé le délai autorisé.") from exc


def terminate_process(pid: int) -> None:
    """Request graceful termination of a local process after explicit confirmation."""
    if isinstance(pid, bool) or pid <= 1:
        raise PortInspectionError("PID invalide : le processus système ne peut pas être terminé ici.")
    if pid == os.getpid():
        raise PortInspectionError("Refus de terminer le processus portctl lui-même.")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError as exc:
        raise PortInspectionError(f"Le processus {pid} n'existe plus.") from exc
    except PermissionError as exc:
        raise PortInspectionError(f"Permission refusée pour terminer le processus {pid}. Utilise sudo si nécessaire.") from exc
    except OSError as exc:
        raise PortInspectionError(f"Impossible de terminer le processus {pid}.") from exc
