from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from portctl.services.ports import PortInspectionError, process_identity, terminate_process


class TunnelError(Exception):
    """Safe, actionable tunnel integration error."""


@dataclass(frozen=True)
class TunnelInfo:
    provider: str
    port: int
    pid: int
    url: str
    identity: str | None = None


_URL_PATTERN = re.compile(r"https://[A-Za-z0-9.-]+")
_START_TIMEOUT_SECONDS = 12


def _validate_port(port: int) -> None:
    if isinstance(port, bool) or not 1 <= port <= 65535:
        raise TunnelError("Le port doit être compris entre 1 et 65535.")


def _state_path(root: Path) -> Path:
    import hashlib

    project_id = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
    return Path.home() / ".cache" / "portctl" / f"tunnels-{project_id}.json"


def _read_state(path: Path) -> list[TunnelInfo]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise TunnelError("Le fichier de suivi des tunnels est illisible. Supprime-le après avoir vérifié les tunnels actifs.") from None
    if not isinstance(data, list):
        raise TunnelError("Le fichier de suivi des tunnels a un format invalide.")

    records: list[TunnelInfo] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        provider, port, pid, url = item.get("provider"), item.get("port"), item.get("pid"), item.get("url")
        identity = item.get("identity")
        if (
            provider not in {"cloudflared", "ngrok"}
            or not all(isinstance(value, int) and not isinstance(value, bool) for value in (port, pid))
            or not 1 <= port <= 65535
            or pid <= 1
        ):
            continue
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        records.append(TunnelInfo(provider, port, pid, url, identity if isinstance(identity, str) and identity else None))
    return records


def _write_state(path: Path, records: list[TunnelInfo]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            os.chmod(stream.name, 0o600)
            json.dump([asdict(record) for record in records], stream)
            stream.write("\n")
            temporary_path = Path(stream.name)
        os.replace(temporary_path, path)
        os.chmod(path, 0o600)
    except OSError as exc:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise TunnelError("Impossible d'enregistrer l'état du tunnel dans ~/.cache/portctl.") from exc


def _process_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _process_is_expected(pid: int, provider: str) -> bool:
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except OSError:
        return False
    process_name = Path(result.stdout.strip()).name
    return result.returncode == 0 and process_name == provider


def _record_is_active(record: TunnelInfo) -> bool:
    if not _process_running(record.pid):
        return False
    if record.identity is None:
        raise TunnelError(
            f"L'identité du tunnel PID {record.pid} n'est pas enregistrée; arrêt automatique refusé. "
            "Vérifie puis arrête manuellement ce processus avant de supprimer son ancien fichier de suivi."
        )
    return (
        _process_is_expected(record.pid, record.provider)
        and process_identity(record.pid) == record.identity
    )


def _extract_public_url(text: str, provider: str) -> str | None:
    if provider == "cloudflared":
        matches = re.findall(r"https://[A-Za-z0-9.-]+\.trycloudflare\.com", text)
        return matches[-1] if matches else None

    for line in reversed(text.splitlines()):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            url = record.get("url")
            if isinstance(url, str) and url.startswith("https://"):
                return url
    matches = [url for url in _URL_PATTERN.findall(text) if "ngrok" in url]
    return matches[-1] if matches else None


def _terminate_tunnel(record: TunnelInfo) -> None:
    if not _process_running(record.pid):
        return
    if record.identity is None:
        raise TunnelError(
            f"L'identité du tunnel PID {record.pid} n'est pas vérifiable; arrêt automatique refusé."
        )
    if (
        not _process_is_expected(record.pid, record.provider)
        or process_identity(record.pid) != record.identity
    ):
        raise TunnelError(f"Le PID {record.pid} ne correspond plus au tunnel {record.provider}; arrêt automatique refusé.")
    try:
        terminate_process(record.pid, expected_identity=record.identity)
    except PortInspectionError as exc:
        if not _process_running(record.pid):
            return
        raise TunnelError(str(exc)) from None


def start_tunnel(root: Path, provider: str, port: int) -> TunnelInfo:
    """Start a local provider process and persist only its public URL and PID."""
    _validate_port(port)
    if provider not in {"cloudflared", "ngrok"}:
        raise TunnelError("Le fournisseur doit être cloudflared ou ngrok.")
    binary = shutil.which(provider)
    if binary is None:
        install_hint = "Installe cloudflared localement" if provider == "cloudflared" else "Installe ngrok localement et configure-le si nécessaire"
        raise TunnelError(f"Binaire {provider} absent. {install_hint}, puis relance `portctl tunnel {port}`.")

    if provider == "cloudflared":
        command = [binary, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"]
    else:
        command = [binary, "http", f"http://127.0.0.1:{port}", "--log=stdout", "--log-format=json"]

    log_path = _state_path(root).with_suffix(f".{os.getpid()}.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log_path.open("w", encoding="utf-8") as output:
            process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
        identity = process_identity(process.pid)
        if identity is None:
            if process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    pass
            raise TunnelError(
                f"Impossible de vérifier l'identité du processus {provider}; le tunnel ne sera pas suivi."
            )
        deadline = time.monotonic() + _START_TIMEOUT_SECONDS
        url: str | None = None
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                text = log_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            url = _extract_public_url(text, provider)
            if url is not None:
                break
            time.sleep(0.2)
        if url is None:
            try:
                terminate_process(process.pid, expected_identity=identity)
            except PortInspectionError:
                pass
            raise TunnelError(
                f"{provider} n'a pas fourni d'URL publique après {_START_TIMEOUT_SECONDS} secondes. "
                "Vérifie le binaire, le réseau et l'authentification ngrok si utilisée."
            )

        record = TunnelInfo(provider=provider, port=port, pid=process.pid, url=url, identity=identity)
        state_path = _state_path(root)
        try:
            records = [item for item in _read_state(state_path) if _record_is_active(item)]
            records.append(record)
            _write_state(state_path, records)
        except TunnelError:
            try:
                terminate_process(process.pid, expected_identity=identity)
            except PortInspectionError:
                pass
            raise
        return record
    except FileNotFoundError as exc:
        raise TunnelError(f"Impossible de lancer {provider}. Vérifie son installation locale.") from exc
    except OSError as exc:
        raise TunnelError(f"Impossible de démarrer le tunnel {provider}.") from exc
    finally:
        log_path.unlink(missing_ok=True)


def active_tunnels(root: Path) -> list[TunnelInfo]:
    state_path = _state_path(root)
    records = _read_state(state_path)
    active = [record for record in records if _record_is_active(record)]
    if len(active) != len(records):
        _write_state(state_path, active)
    return active


def stop_tunnels(root: Path) -> int:
    """Stop only provider processes recorded by portctl for this project."""
    state_path = _state_path(root)
    records = _read_state(state_path)
    stopped = 0
    remaining: list[TunnelInfo] = []
    for record in records:
        if not _process_running(record.pid):
            continue
        _terminate_tunnel(record)
        stopped += 1
    _write_state(state_path, remaining)
    return stopped
