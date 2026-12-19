import asyncio
from pathlib import Path

from textual.widgets import DataTable, Static

from portctl.models import EnvConfig, PortConfig, ProjectConfig
from portctl.tui import app as tui_module
from portctl.tui.app import PortctlTui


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
