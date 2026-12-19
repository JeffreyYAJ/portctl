import json
import os
import subprocess
from pathlib import Path

import pytest

from portctl.services import tunnels
from portctl.services.tunnels import TunnelError


def test_extract_cloudflared_url_ignores_other_links() -> None:
    text = "Docs: https://developers.cloudflare.com/\nhttps://random-words.trycloudflare.com"

    assert tunnels._extract_public_url(text, "cloudflared") == "https://random-words.trycloudflare.com"


def test_extract_ngrok_url_from_json_log() -> None:
    log = json.dumps({"msg": "started tunnel", "url": "https://example.ngrok-free.app"})

    assert tunnels._extract_public_url(log, "ngrok") == "https://example.ngrok-free.app"


def test_missing_tunnel_binary_has_actionable_error(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tunnels.shutil, "which", lambda _: None)

    with pytest.raises(TunnelError, match="Binaire cloudflared absent"):
        tunnels.start_tunnel(tmp_path, "cloudflared", 8000)


def test_start_tunnel_persists_only_provider_metadata(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tunnels.shutil, "which", lambda _: "/usr/bin/cloudflared")
    monkeypatch.setattr(tunnels, "_state_path", lambda _: tmp_path / "tunnels.json")

    class FakeProcess:
        pid = 123456

        def poll(self):
            return None

    def fake_popen(command, *, stdout, **kwargs):
        stdout.write("Quick Tunnel: https://safe-id.trycloudflare.com\n")
        stdout.flush()
        return FakeProcess()

    monkeypatch.setattr(tunnels.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(tunnels, "_process_running", lambda pid: True)

    info = tunnels.start_tunnel(tmp_path, "cloudflared", 8000)

    assert info.url == "https://safe-id.trycloudflare.com"
    state = (tmp_path / "tunnels.json").read_text(encoding="utf-8")
    assert "safe-id.trycloudflare.com" in state
    assert "secret" not in state.lower()
    if os.name == "posix":
        assert (tmp_path / "tunnels.json").stat().st_mode & 0o777 == 0o600


def test_stop_tunnels_refuses_reused_pid_and_preserves_record(tmp_path: Path, monkeypatch) -> None:
    state_path = tmp_path / "tunnels.json"
    monkeypatch.setattr(tunnels, "_state_path", lambda _: state_path)
    state_path.write_text(
        json.dumps([{"provider": "ngrok", "port": 8000, "pid": 9999, "url": "https://example.ngrok.app"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(tunnels, "_process_running", lambda pid: True)
    monkeypatch.setattr(tunnels, "_process_is_expected", lambda pid, provider: False)

    with pytest.raises(TunnelError, match="arrêt automatique refusé"):
        tunnels.stop_tunnels(tmp_path)

    assert "9999" in state_path.read_text(encoding="utf-8")


def test_start_tunnel_rolls_back_if_state_cannot_be_saved(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tunnels.shutil, "which", lambda _: "/usr/bin/cloudflared")
    monkeypatch.setattr(tunnels, "_state_path", lambda _: tmp_path / "tunnels.json")
    monkeypatch.setattr(tunnels, "_process_running", lambda pid: True)
    killed: list[int] = []
    monkeypatch.setattr(tunnels.os, "killpg", lambda pid, sig: killed.append(pid))

    def fail_write(path, records):
        raise TunnelError("write failed")

    monkeypatch.setattr(tunnels, "_write_state", fail_write)

    class FakeProcess:
        pid = 123456

        def poll(self):
            return None

    def fake_popen(command, *, stdout, **kwargs):
        stdout.write("https://safe-id.trycloudflare.com\n")
        stdout.flush()
        return FakeProcess()

    monkeypatch.setattr(tunnels.subprocess, "Popen", fake_popen)

    with pytest.raises(TunnelError, match="write failed"):
        tunnels.start_tunnel(tmp_path, "cloudflared", 8000)

    assert killed == [123456]
