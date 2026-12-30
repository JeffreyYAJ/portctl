import asyncio
from pathlib import Path

from textual.widgets import DataTable, RichLog, Static

from portctl.models import ComposeConfig, EnvConfig, PortConfig, ProjectConfig
from portctl.tui import app as tui_module
from portctl.tui.app import PortctlTui
from portctl.services.ports import PortInspectionError, PortOccupant


def test_tui_mounts_summary_and_declared_ports(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=local-secret\n", encoding="utf-8")
    config = ProjectConfig(project="demo", env=EnvConfig(), ports=[PortConfig("API", 8080)])
    monkeypatch.setattr(tui_module, "check_daemon", lambda: None)
    monkeypatch.setattr(tui_module, "active_tunnels", lambda root: [])
    monkeypatch.setattr(tui_module, "inspect_port", lambda port: [])

    async def run_app() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.pause()
            summary = pilot.app.query_one("#summary", Static)
            assert "ENV:" in str(summary.renderable)
            assert "RUNNING" in str(summary.renderable)
            table = pilot.app.query_one("#services", DataTable)
            assert table.row_count == 1

    asyncio.run(run_app())


def test_tui_free_port_refuses_process_replaced_after_confirmation(tmp_path: Path, monkeypatch) -> None:
    inspections = iter(
        [
            [PortOccupant(port=8080, pid=4321, process="python")],
            [PortOccupant(port=8080, pid=9876, process="other")],
        ]
    )
    terminated: list[int] = []

    async def no_refresh(self) -> None:
        return None

    async def confirm(self, screen) -> bool:
        return True

    monkeypatch.setattr(PortctlTui, "refresh_state", no_refresh)
    monkeypatch.setattr(PortctlTui, "push_screen_wait", confirm)
    monkeypatch.setattr(tui_module, "inspect_port", lambda port: next(inspections))
    monkeypatch.setattr(tui_module, "process_identity", lambda pid: "original-instance")
    monkeypatch.setattr(tui_module, "terminate_process", lambda pid, identity: terminated.append(pid))

    config = ProjectConfig(project="demo", env=EnvConfig(), ports=[PortConfig("API", 8080)])

    async def run_action() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.app.action_free_port()

    asyncio.run(run_action())

    assert terminated == []


def test_tui_free_port_refuses_when_identity_is_unavailable(tmp_path: Path, monkeypatch) -> None:
    occupant = PortOccupant(port=8080, pid=4321, process="python")
    terminated: list[int] = []
    inspected: list[int] = []

    async def no_refresh(self) -> None:
        return None

    async def unexpected_confirmation(self, screen) -> bool:
        raise AssertionError("La confirmation ne doit pas être demandée sans identité fiable")

    monkeypatch.setattr(PortctlTui, "refresh_state", no_refresh)
    monkeypatch.setattr(PortctlTui, "push_screen_wait", unexpected_confirmation)
    monkeypatch.setattr(tui_module, "inspect_port", lambda port: inspected.append(port) or [occupant])
    monkeypatch.setattr(tui_module, "process_identity", lambda pid: None)
    monkeypatch.setattr(tui_module, "terminate_process", lambda pid, identity: terminated.append(pid))

    config = ProjectConfig(project="demo", env=EnvConfig(), ports=[PortConfig("API", 8080)])

    async def run_action() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.app.action_free_port()

    asyncio.run(run_action())

    assert inspected == [8080]
    assert terminated == []


def test_tui_marks_port_unknown_when_inspection_fails(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tui_module, "check_daemon", lambda: None)
    monkeypatch.setattr(tui_module, "active_tunnels", lambda root: [])
    monkeypatch.setattr(
        tui_module,
        "inspect_port",
        lambda port: (_ for _ in ()).throw(PortInspectionError("ss failed")),
    )
    config = ProjectConfig(project="demo", env=EnvConfig(), ports=[PortConfig("API", 8080)])

    async def run_app() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.pause()
            table = pilot.app.query_one("#services", DataTable)
            assert table.get_row_at(0)[3] == "UNKNOWN"

    asyncio.run(run_app())


def test_tui_reports_malformed_dotenv_without_leaking_values(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (tmp_path / ".env").write_text('TOKEN=local\nBROKEN="tui-super-secret\n', encoding="utf-8")
    messages: list[str] = []
    monkeypatch.setattr(tui_module, "check_daemon", lambda: None)
    monkeypatch.setattr(tui_module, "active_tunnels", lambda root: [])
    monkeypatch.setattr(PortctlTui, "_write_log", lambda self, message: messages.append(message))
    config = ProjectConfig(project="demo", env=EnvConfig())

    async def run_app() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.pause()

    asyncio.run(run_app())

    assert any("mal formé (ligne 2)" in message for message in messages)
    assert all("tui-super-secret" not in message for message in messages)


def test_tui_does_not_start_raw_docker_log_stream_by_default(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    config = ProjectConfig(
        project="demo",
        env=EnvConfig(),
        compose=ComposeConfig(file="compose.yaml", services=["api"]),
    )
    monkeypatch.setattr(tui_module, "check_daemon", lambda: None)
    monkeypatch.setattr(tui_module, "active_tunnels", lambda root: [])
    monkeypatch.setattr(
        tui_module,
        "compose_logs",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("compose_logs ne doit pas être appelé")),
    )

    async def run_app() -> None:
        async with PortctlTui(tmp_path, config).run_test() as pilot:
            await pilot.pause()
            log_widget = pilot.app.query_one("#logs", RichLog)
            assert "masqués" in str(log_widget.lines)

    asyncio.run(run_app())
