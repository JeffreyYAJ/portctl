from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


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


def _run_inspection_tool(tool: str, command: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except FileNotFoundError:
        raise
    except subprocess.TimeoutExpired as exc:
        raise PortInspectionError(f"L'inspection avec {tool} a dépassé le délai autorisé.") from exc
    except PermissionError as exc:
        raise PortInspectionError(
            f"Permission refusée pendant l'inspection avec {tool}. Vérifie les droits d'accès aux informations réseau."
        ) from exc
    except OSError as exc:
        raise PortInspectionError(
            f"Impossible de lancer {tool}. Vérifie son installation et les permissions du système."
        ) from exc


def _check_inspection_result(tool: str, result: subprocess.CompletedProcess[str]) -> None:
    if "permission denied" in result.stderr.lower():
        raise PortInspectionError(
            f"Permission refusée pendant l'inspection avec {tool}. Vérifie les droits d'accès aux informations réseau."
        )
    accepted_codes = (0, 1) if tool == "lsof" else (0,)
    if result.returncode not in accepted_codes:
        raise PortInspectionError(
            f"L'outil {tool} a échoué lors de l'inspection. Vérifie son installation et ses permissions."
        )


def _inspect_with_ss(port: int) -> list[PortOccupant]:
    result = _run_inspection_tool("ss", ["ss", "-H", "-ltnp", f"sport = :{port}"])
    _check_inspection_result("ss", result)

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
    result = _run_inspection_tool("lsof", ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"])
    _check_inspection_result("lsof", result)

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
            raise PortInspectionError("Outils d'inspection absents. Installe ss (iproute2) ou lsof.") from exc


def process_identity(pid: int) -> str | None:
    """Return a token that distinguishes a process instance from a reused PID."""
    if isinstance(pid, bool) or pid <= 1:
        return None

    if sys.platform.startswith("linux"):
        try:
            boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
            fields_after_name = stat.rsplit(")", 1)[1].split()
            if not boot_id or len(fields_after_name) <= 19:
                return None
            return f"linux:{boot_id}:{fields_after_name[19]}"
        except (OSError, UnicodeError, IndexError):
            return None

    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["ps", "-p", str(pid), "-o", "lstart=", "-o", "comm="],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        identity = " ".join(result.stdout.split())
        return f"darwin:{identity}" if result.returncode == 0 and identity else None

    return None


def terminate_process(pid: int, expected_identity: str | None = None) -> None:
    """Send SIGTERM only if the PID still refers to the inspected process."""
    if isinstance(pid, bool) or pid <= 1:
        raise PortInspectionError("PID invalide : le processus système ne peut pas être terminé ici.")
    if pid == os.getpid():
        raise PortInspectionError("Refus de terminer le processus portctl lui-même.")

    if not expected_identity:
        raise PortInspectionError(f"Identité du processus {pid} non vérifiable; arrêt automatique refusé.")

    use_pidfd = (
        sys.platform.startswith("linux")
        and hasattr(os, "pidfd_open")
        and hasattr(signal, "pidfd_send_signal")
    )
    try:
        if use_pidfd:
            pidfd = os.pidfd_open(pid, 0)
            try:
                if process_identity(pid) != expected_identity:
                    raise PortInspectionError(f"Le processus {pid} a changé depuis l'inspection; arrêt refusé.")
                signal.pidfd_send_signal(pidfd, signal.SIGTERM)
            finally:
                os.close(pidfd)
        else:
            if process_identity(pid) != expected_identity:
                raise PortInspectionError(f"Le processus {pid} a changé depuis l'inspection; arrêt refusé.")
            os.kill(pid, signal.SIGTERM)
    except PortInspectionError:
        raise
    except ProcessLookupError as exc:
        raise PortInspectionError(f"Le processus {pid} n'existe plus.") from exc
    except PermissionError as exc:
        raise PortInspectionError(f"Permission refusée pour terminer le processus {pid}. Utilise sudo si nécessaire.") from exc
    except OSError as exc:
        raise PortInspectionError(f"Impossible de terminer le processus {pid}.") from exc
