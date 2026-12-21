import signal
import subprocess
from pathlib import Path

import pytest

from portctl.services import ports
from portctl.services.ports import PortInspectionError, inspect_port, terminate_process


def test_inspect_port_parses_linux_ss_without_exposing_arguments(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        assert command == ["ss", "-H", "-ltnp", "sport = :8080"]
        return subprocess.CompletedProcess(
            command,
            0,
            stdout='LISTEN 0 128 127.0.0.1:8080 0.0.0.0:* users:(("python",pid=4321,fd=5))\n',
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert inspect_port(8080)[0].pid == 4321
    assert inspect_port(8080)[0].process == "python"


def test_inspect_port_falls_back_to_lsof(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[0] == "ss":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 0, stdout="p4321\ncpython\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert inspect_port(3000)[0].process == "python"
    assert calls[-1][0] == "lsof"


def test_inspect_port_rejects_invalid_port() -> None:
    with pytest.raises(PortInspectionError, match="1 et 65535"):
        inspect_port(65536)


def test_inspect_port_normalizes_ss_permission_error(monkeypatch) -> None:
    def fail_with_permission_error(*args, **kwargs):
        raise PermissionError

    monkeypatch.setattr(subprocess, "run", fail_with_permission_error)

    with pytest.raises(PortInspectionError, match="Permission refusée.*ss"):
        inspect_port(8080)


def test_inspect_port_normalizes_ss_timeout(monkeypatch) -> None:
    def fail_with_timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, timeout=5)

    monkeypatch.setattr(subprocess, "run", fail_with_timeout)

    with pytest.raises(PortInspectionError, match="ss.*dépassé le délai"):
        inspect_port(8080)


def test_inspect_port_normalizes_ss_nonzero_exit_code(monkeypatch) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 2, stdout="", stderr="private details"),
    )

    with pytest.raises(PortInspectionError, match="ss.*échoué") as error:
        inspect_port(8080)

    assert "private details" not in str(error.value)


def test_inspect_port_normalizes_lsof_timeout(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        raise subprocess.TimeoutExpired(command, timeout=5)

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(PortInspectionError, match="lsof.*dépassé le délai"):
        inspect_port(8080)


def test_inspect_port_normalizes_lsof_permission_error(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        raise PermissionError

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(PortInspectionError, match="Permission refusée.*lsof"):
        inspect_port(8080)


def test_inspect_port_normalizes_lsof_system_error(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        raise OSError("private low-level details")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(PortInspectionError, match="Impossible de lancer lsof") as error:
        inspect_port(8080)

    assert "private low-level details" not in str(error.value)


def test_inspect_port_normalizes_lsof_nonzero_exit_code(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 2, stdout="", stderr="private low-level details")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(PortInspectionError, match="lsof.*échoué") as error:
        inspect_port(8080)

    assert "private low-level details" not in str(error.value)


def test_inspect_port_accepts_lsof_no_match_exit_code(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert inspect_port(8080) == []


def test_inspect_port_does_not_treat_lsof_permission_denial_as_free_port(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ss":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="Permission denied")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(PortInspectionError, match="Permission refusée.*lsof"):
        inspect_port(8080)


def test_inspect_port_reports_when_both_inspection_tools_are_missing(monkeypatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError))

    with pytest.raises(PortInspectionError, match="ss.*lsof"):
        inspect_port(8080)


def test_process_identity_uses_linux_boot_id_and_start_ticks(monkeypatch) -> None:
    tail = ["S", *(["0"] * 18), "987654"]

    def fake_read_text(path, **kwargs):
        if str(path) == "/proc/sys/kernel/random/boot_id":
            return "boot-token\n"
        if str(path) == "/proc/4321/stat":
            return f"4321 (python worker) {' '.join(tail)}"
        raise FileNotFoundError

    monkeypatch.setattr(ports.sys, "platform", "linux")
    monkeypatch.setattr(Path, "read_text", fake_read_text)

    assert ports.process_identity(4321) == "linux:boot-token:987654"


def test_terminate_process_requires_a_captured_identity(monkeypatch) -> None:
    monkeypatch.setattr(ports.os, "kill", lambda *args: pytest.fail("SIGTERM ne doit pas être envoyé"))

    with pytest.raises(PortInspectionError, match="Identité.*non vérifiable"):
        terminate_process(4321)


def test_terminate_process_refuses_changed_identity(monkeypatch) -> None:
    monkeypatch.setattr(ports.sys, "platform", "darwin")
    monkeypatch.setattr(ports, "process_identity", lambda pid: "new-instance")
    monkeypatch.setattr(ports.os, "kill", lambda *args: pytest.fail("SIGTERM ne doit pas être envoyé"))

    with pytest.raises(PortInspectionError, match="a changé depuis l'inspection"):
        terminate_process(4321, expected_identity="old-instance")


def test_terminate_process_uses_pidfd_for_verified_linux_process(monkeypatch) -> None:
    if not hasattr(ports.os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        pytest.skip("pidfd n'est pas disponible dans cet environnement")

    calls: list[tuple] = []
    monkeypatch.setattr(ports.sys, "platform", "linux")
    monkeypatch.setattr(ports, "process_identity", lambda pid: "same-instance")
    monkeypatch.setattr(ports.os, "pidfd_open", lambda pid, flags: 99)
    monkeypatch.setattr(signal, "pidfd_send_signal", lambda fd, sig: calls.append((fd, sig)))
    monkeypatch.setattr(ports.os, "close", lambda fd: calls.append(("close", fd)))

    terminate_process(4321, expected_identity="same-instance")

    assert calls == [(99, signal.SIGTERM), ("close", 99)]


def test_terminate_process_closes_pidfd_without_signaling_reused_pid(monkeypatch) -> None:
    if not hasattr(ports.os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        pytest.skip("pidfd n'est pas disponible dans cet environnement")

    calls: list[tuple] = []
    identities = iter(("new-instance",))
    monkeypatch.setattr(ports.sys, "platform", "linux")
    monkeypatch.setattr(ports, "process_identity", lambda pid: next(identities))
    monkeypatch.setattr(ports.os, "pidfd_open", lambda pid, flags: 99)
    monkeypatch.setattr(signal, "pidfd_send_signal", lambda fd, sig: calls.append((fd, sig)))
    monkeypatch.setattr(ports.os, "close", lambda fd: calls.append(("close", fd)))

    with pytest.raises(PortInspectionError, match="a changé depuis l'inspection"):
        terminate_process(4321, expected_identity="old-instance")

    assert calls == [("close", 99)]
