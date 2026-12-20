from pathlib import Path

import typer
from rich.console import Console

from portctl import __version__
from portctl.config import ConfigError, load_config, write_detected_manifest
from portctl.models import ProjectConfig
from portctl.services.docker import DockerError, check_daemon, compose_down, compose_up
from portctl.services.env_check import check_environment
from portctl.services.ports import PortInspectionError, inspect_port, process_identity, terminate_process
from portctl.services.tunnels import TunnelError, start_tunnel, stop_tunnels
from portctl.tui.app import PortctlTui

app = typer.Typer(
    name="portctl",
    help="Valide et orchestre un environnement de développement local.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"portctl {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Afficher la version et quitter.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """Commandes locales de portctl."""


@app.command()
def init(
    force: bool = typer.Option(False, "--force", help="Remplacer le manifeste existant."),
) -> None:
    """Générer portctl.yaml à partir des fichiers du dossier courant."""
    try:
        manifest = write_detected_manifest(Path.cwd(), force=force)
    except ConfigError as exc:
        console.print(f"[red]Erreur :[/red] {exc}")
        raise typer.Exit(code=1) from None
    console.print(f"Manifeste créé : [bold]{manifest.name}[/bold]")


def _perform_checks(root: Path) -> tuple[bool, ProjectConfig | None]:
    try:
        config = load_config(root)
    except ConfigError as exc:
        console.print(f"[red]Erreur de configuration :[/red] {exc}")
        return False, None

    env_result = check_environment(root, config.env)
    for key_status in env_result.keys:
        style = "green" if key_status.status == "OK" else "red"
        console.print(f"ENV {key_status.key}: [{style}]{key_status.status}[/{style}]")
    for key in env_result.duplicate_keys:
        console.print(f"[red]ENV {key}: DUPLICATE[/red]")
    for error in env_result.errors:
        console.print(f"[red]ENV erreur :[/red] {error}")

    checks_ok = env_result.ok
    for port_config in config.ports:
        try:
            occupants = inspect_port(port_config.port)
        except PortInspectionError as exc:
            console.print(f"[red]PORT {port_config.port} :[/red] {exc}")
            checks_ok = False
            continue
        if not occupants:
            console.print(f"PORT {port_config.port} ({port_config.name}): [green]AVAILABLE[/green]")
            continue
        checks_ok = False
        for occupant in occupants:
            pid = str(occupant.pid) if occupant.pid is not None else "PID inconnu"
            console.print(f"[red]PORT {port_config.port} ({port_config.name}): CONFLICT[/red] — {occupant.process}, {pid}")

    try:
        check_daemon()
        console.print("DOCKER: [green]RUNNING[/green]")
    except DockerError as exc:
        console.print(f"[red]DOCKER :[/red] {exc}")
        checks_ok = False

    if checks_ok:
        console.print("[green]Toutes les vérifications ont réussi.[/green]")
        return True, config
    console.print("[red]Vérifications échouées. Corrige les éléments signalés puis relance `portctl check`.[/red]")
    return False, config


@app.command()
def check() -> None:
    """Vérifier les clés d'environnement, les ports et Docker."""
    ok, _ = _perform_checks(Path.cwd())
    if not ok:
        raise typer.Exit(code=1)


@app.command()
def free(
    port: int = typer.Argument(..., min=1, max=65535, help="Port TCP à libérer."),
) -> None:
    """Afficher le processus occupant un port et proposer son arrêt."""
    try:
        occupants = inspect_port(port)
    except PortInspectionError as exc:
        console.print(f"[red]Erreur :[/red] {exc}")
        raise typer.Exit(code=1) from None

    if not occupants:
        console.print(f"Le port {port} est libre.")
        return

    for occupant in occupants:
        if occupant.pid is None:
            console.print(f"Port {port} occupé par {occupant.process}, PID non accessible.")
            continue
        console.print(f"Port {port} occupé par {occupant.process} (PID {occupant.pid}).")
        identity = process_identity(occupant.pid)
        if identity is None:
            console.print(f"Identité du processus {occupant.pid} non vérifiable; arrêt automatique refusé.")
            continue
        if not typer.confirm(f"Envoyer SIGTERM au processus {occupant.pid} ?", default=False):
            continue
        try:
            current_occupants = inspect_port(port)
        except PortInspectionError as exc:
            console.print(f"[red]Erreur :[/red] {exc}")
            raise typer.Exit(code=1) from None
        if not any(
            current.pid == occupant.pid and current.process == occupant.process
            for current in current_occupants
        ):
            console.print(f"Le processus sur le port {port} a changé; aucun signal n'a été envoyé.")
            continue
        try:
            terminate_process(occupant.pid, expected_identity=identity)
        except PortInspectionError as exc:
            console.print(f"[red]Erreur :[/red] {exc}")
            raise typer.Exit(code=1) from None
        console.print(f"SIGTERM envoyé au processus {occupant.pid}.")


@app.command()
def tunnel(
    port: int = typer.Argument(..., min=1, max=65535, help="Port local à exposer temporairement."),
) -> None:
    """Ouvrir un tunnel local avec le fournisseur configuré."""
    root = Path.cwd()
    try:
        config = load_config(root)
        provider = config.tunnel.provider if config.tunnel else "cloudflared"
        info = start_tunnel(root, provider, port)
    except (ConfigError, TunnelError) as exc:
        console.print(f"[red]Tunnel impossible :[/red] {exc}")
        raise typer.Exit(code=1) from None
    console.print(f"URL publique : [bold]{info.url}[/bold]")
    console.print(f"Le service local sur le port {port} est désormais accessible depuis Internet ({provider}).")
    console.print("Arrête ce tunnel avec `portctl down`.")


@app.command()
def up() -> None:
    """Vérifier le projet, démarrer Compose puis ouvrir le tableau de bord."""
    root = Path.cwd()
    ok, config = _perform_checks(root)
    if not ok or config is None:
        raise typer.Exit(code=1)
    if config.compose is not None:
        try:
            compose_up(root, config.compose)
        except DockerError as exc:
            console.print(f"[red]Démarrage impossible :[/red] {exc}")
            raise typer.Exit(code=1) from None
    PortctlTui(root, config).run()


@app.command()
def down() -> None:
    """Arrêter les tunnels portctl et les services du projet."""
    root = Path.cwd()
    try:
        config = load_config(root)
    except ConfigError as exc:
        console.print(f"[red]Erreur de configuration :[/red] {exc}")
        raise typer.Exit(code=1) from None

    failed = False
    try:
        stopped = stop_tunnels(root)
        console.print(f"Tunnels portctl arrêtés : {stopped}.")
    except TunnelError as exc:
        console.print(f"[red]Arrêt des tunnels impossible :[/red] {exc}")
        failed = True
    if config.compose is not None:
        try:
            compose_down(root, config.compose)
            console.print("Services Docker Compose arrêtés.")
        except DockerError as exc:
            console.print(f"[red]Arrêt Docker impossible :[/red] {exc}")
            failed = True
    if failed:
        raise typer.Exit(code=1)
