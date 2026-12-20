from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Label, RichLog, Static

from portctl.config import ConfigError, load_config
from portctl.models import ProjectConfig
from portctl.services.docker import (
    DockerError,
    check_daemon,
    compose_down,
    compose_logs,
    compose_restart,
    compose_status,
    compose_up,
)
from portctl.services.env_check import check_environment, redact_environment_values
from portctl.services.ports import PortInspectionError, inspect_port, process_identity, terminate_process
from portctl.services.tunnels import TunnelError, active_tunnels, start_tunnel, stop_tunnels


class ConfirmScreen(ModalScreen[bool]):
    CSS = """
    ConfirmScreen { align: center middle; }
    #confirm-box { width: 64; height: auto; padding: 1 2; border: round $warning; background: $surface; }
    #confirm-actions { height: 3; align-horizontal: right; }
    #confirm-actions Button { margin-left: 1; }
    """

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-box"):
            yield Label(self.message)
            with Horizontal(id="confirm-actions"):
                yield Button("Annuler", id="cancel")
                yield Button("Terminer", variant="error", id="confirm")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


class PortctlTui(App[None]):
    TITLE = "portctl"
    CSS = """
    Screen { layout: vertical; }
    #summary { height: 3; padding: 1; border: round $primary; }
    #main { height: 1fr; }
    #services-pane { width: 1fr; min-width: 38; }
    #logs-pane { width: 2fr; }
    #services, #logs { height: 1fr; border: round $surface-lighten-2; }
    #tunnel-status { height: 3; padding: 1; border: round $secondary; }
    """
    BINDINGS = [
        Binding("u", "up_services", "up"),
        Binding("d", "down_services", "down"),
        Binding("r", "restart_service", "restart"),
        Binding("t", "open_tunnel", "tunnel"),
        Binding("k", "free_port", "free port"),
        Binding("c", "check", "check"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, root: Path, config: ProjectConfig) -> None:
        super().__init__()
        self.root = root.resolve()
        self.config = config
        self._selected_service: str | None = config.compose.services[0] if config.compose and config.compose.services else None
        self._log_process: subprocess.Popen[str] | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Initialisation…", id="summary")
        with Horizontal(id="main"):
            with Vertical(id="services-pane"):
                yield Static("SERVICES & PORTS")
                yield DataTable(id="services")
            with Vertical(id="logs-pane"):
                yield Static("LOGS")
                yield RichLog(id="logs", wrap=True, markup=False, highlight=False)
        yield Static("TUNNEL: OFF", id="tunnel-status")
        yield Footer()

    async def on_mount(self) -> None:
        table = self.query_one("#services", DataTable)
        table.add_columns("Type", "Nom", "Port", "État")
        await self.refresh_state()
        self._start_log_stream()

    async def on_unmount(self) -> None:
        process = self._log_process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, 2)
            except subprocess.TimeoutExpired:
                process.kill()

    async def refresh_state(self) -> None:
        env_result = check_environment(self.root, self.config.env)
        env_ok = env_result.ok
        docker_state = "OFF"
        docker_services = []
        docker_error = ""
        try:
            await asyncio.to_thread(check_daemon)
            docker_state = "RUNNING"
            if self.config.compose is not None:
                docker_services = await asyncio.to_thread(compose_status, self.root, self.config.compose)
        except DockerError as exc:
            docker_error = str(exc)

        try:
            tunnel_records = active_tunnels(self.root)
        except TunnelError as exc:
            tunnel_records = []
            self._write_log(f"État des tunnels indisponible : {exc}")
        summary = self.query_one("#summary", Static)
        summary.update(
            f"ENV: [{'green' if env_ok else 'red'}]{'OK' if env_ok else 'ERROR'}[/] "
            f"| DOCKER: [{'green' if docker_state == 'RUNNING' else 'yellow'}]{docker_state}[/] "
            f"| TUNNEL: {'ON' if tunnel_records else 'OFF'}"
        )

        table = self.query_one("#services", DataTable)
        table.clear(columns=True)
        table.add_columns("Type", "Nom", "Port", "État")
        compose_by_name = {item.name: item for item in docker_services}
        if self.config.compose is not None:
            service_names = self.config.compose.services or list(compose_by_name)
            for name in service_names:
                status = compose_by_name.get(name)
                state = status.health or status.state if status else "STOPPED"
                table.add_row("SERVICE", name, "—", state, key=f"service:{name}")

        for port in self.config.ports:
            try:
                occupants = await asyncio.to_thread(inspect_port, port.port)
                state = "CONFLICT" if occupants else "AVAILABLE"
            except PortInspectionError:
                occupants = []
                state = "UNKNOWN"
            table.add_row("PORT", port.name, str(port.port), state, key=f"port:{port.port}")

        if docker_error:
            self._write_log(f"Docker : {docker_error}")
        for error in env_result.errors:
                identity = await asyncio.to_thread(process_identity, occupant.pid)
                if identity is None:
                    self._write_log(f"Identité du PID {occupant.pid} non vérifiable; arrêt automatique refusé.")
                    return
            self._write_log(f"ENV : {error}")
        if not env_ok:
            for item in env_result.keys:
                self._write_log(f"ENV {item.key}: {item.status}")
            for key in env_result.duplicate_keys:
                        current_occupants = await asyncio.to_thread(inspect_port, port_config.port)

                        self._write_log(f"Nouvelle inspection impossible : {exc}")
                        return
                    if not any(
                        current.pid == occupant.pid and current.process == occupant.process
                        for current in current_occupants
                    ):
                        self._write_log(f"Le processus sur le port {port_config.port} a changé; aucun signal n'a été envoyé.")
                        return
                    try:
                        await asyncio.to_thread(terminate_process, occupant.pid, identity)
                    except PortInspectionError as exc:
                        self._write_log(f"Arrêt impossible : {exc}")
                        return
                    self._write_log(f"SIGTERM envoyé au PID {occupant.pid}.")
        if tunnel_records:
            tunnel_status.update("TUNNEL ACTIF — " + " | ".join(f"{item.port} → {item.url}" for item in tunnel_records))
        else:
            tunnel_status.update("Aucun tunnel actif. Appuie sur [t] pour exposer le port configuré.")

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key is not None:
            key = str(event.row_key.value)
            if key.startswith("service:"):
                self._selected_service = key.removeprefix("service:")

    def _write_log(self, message: str) -> None:
        self.query_one("#logs", RichLog).write(message)

    def _start_log_stream(self) -> None:
        if self.config.compose is None:
            return
        try:
            self._log_process = compose_logs(self.root, self.config.compose, self._selected_service)
        except DockerError as exc:
            self._write_log(f"Logs indisponibles : {exc}")
            return
        self.run_worker(self._stream_logs, thread=True, exclusive=True, name="compose-logs")

    def _stream_logs(self) -> None:
        process = self._log_process
        if process is None or process.stdout is None:
            return
        for line in iter(process.stdout.readline, ""):
            safe_line = redact_environment_values(line.rstrip("\n"), self.root / self.config.env.file)
            self.call_from_thread(self._write_log, safe_line)

    async def action_check(self) -> None:
        await self.refresh_state()
        self._write_log("Vérifications actualisées.")

    async def action_up_services(self) -> None:
        if self.config.compose is None:
            self._write_log("Aucun fichier Compose configuré; rien à démarrer.")
            return
        try:
            await asyncio.to_thread(compose_up, self.root, self.config.compose)
            self._write_log("Services Compose démarrés.")
        except DockerError as exc:
            self._write_log(f"Démarrage impossible : {exc}")
        await self.refresh_state()

    async def action_down_services(self) -> None:
        tunnel_error = ""
        try:
            stopped = await asyncio.to_thread(stop_tunnels, self.root)
            self._write_log(f"Tunnels arrêtés : {stopped}.")
        except TunnelError as exc:
            tunnel_error = str(exc)
        if self.config.compose is not None:
            try:
                await asyncio.to_thread(compose_down, self.root, self.config.compose)
                self._write_log("Services Compose arrêtés.")
            except DockerError as exc:
                self._write_log(f"Arrêt Compose impossible : {exc}")
        if tunnel_error:
            self._write_log(f"Arrêt tunnel impossible : {tunnel_error}")
        await self.refresh_state()

    async def action_restart_service(self) -> None:
        if self.config.compose is None:
            self._write_log("Aucun service Compose configuré.")
            return
        try:
            await asyncio.to_thread(compose_restart, self.root, self.config.compose, self._selected_service)
            self._write_log(f"Service redémarré : {self._selected_service or 'tous'}.")
        except DockerError as exc:
            self._write_log(f"Redémarrage impossible : {exc}")
        await self.refresh_state()

    async def action_open_tunnel(self) -> None:
        provider = self.config.tunnel.provider if self.config.tunnel else "cloudflared"
        if self.config.tunnel:
            port = self.config.tunnel.default_port
        elif self.config.ports:
            port = self.config.ports[0].port
        else:
            self._write_log("Configure un port dans portctl.yaml avant d'ouvrir un tunnel.")
            return
        try:
            info = await asyncio.to_thread(start_tunnel, self.root, provider, port)
        except TunnelError as exc:
            self._write_log(f"Tunnel impossible : {exc}")
            return
        self._write_log(f"URL publique : {info.url} — le service sur le port {port} est exposé à Internet.")
        await self.refresh_state()

    async def action_free_port(self) -> None:
        for port_config in self.config.ports:
            try:
                occupants = await asyncio.to_thread(inspect_port, port_config.port)
            except PortInspectionError as exc:
                self._write_log(f"Inspection impossible : {exc}")
                return
            if not occupants:
                continue
            occupant = occupants[0]
            if occupant.pid is None:
                self._write_log(f"Port {port_config.port} occupé par {occupant.process}; PID non accessible.")
                return
            confirmed = await self.push_screen_wait(
                ConfirmScreen(f"Envoyer SIGTERM à {occupant.process} (PID {occupant.pid}) sur le port {port_config.port} ?")
            )
            if confirmed:
                try:
                    await asyncio.to_thread(terminate_process, occupant.pid)
                    self._write_log(f"SIGTERM envoyé au PID {occupant.pid}.")
                except PortInspectionError as exc:
                    self._write_log(f"Arrêt impossible : {exc}")
            return
        self._write_log("Aucun conflit de port déclaré.")
