import subprocess

import pytest

from portctl.services.ports import PortInspectionError, inspect_port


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
