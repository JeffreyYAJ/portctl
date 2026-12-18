from pathlib import Path

import typer
from rich.console import Console

from portctl import __version__
from portctl.config import ConfigError, load_config, write_detected_manifest
from portctl.services.env_check import check_environment
from portctl.services.ports import PortInspectionError, inspect_port, terminate_process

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


@app.command()
def check() -> None:
    """Vérifier les clés d'environnement et les ports déclarés."""
    try:
        config = load_config(Path.cwd())
    except ConfigError as exc:
        console.print(f"[red]Erreur de configuration :[/red] {exc}")
        raise typer.Exit(code=1) from None

    env_result = check_environment(Path.cwd(), config.env)
    for key_status in env_result.keys:
        style = "green" if key_status.status == "OK" else "red"
        console.print(f"ENV {key_status.key}: [{style}]{key_status.status}[/{style}]")
    for key in env_result.duplicate_keys:
        console.print(f"[red]ENV {key}: DUPLICATE[/red]")
    for error in env_result.errors:
        console.print(f"[red]ENV erreur :[/red] {error}")

    ports_ok = True
    for port_config in config.ports:
        try:
            occupants = inspect_port(port_config.port)
        except PortInspectionError as exc:
            console.print(f"[red]PORT {port_config.port} :[/red] {exc}")
            ports_ok = False
            continue
        if not occupants:
            console.print(f"PORT {port_config.port} ({port_config.name}): [green]AVAILABLE[/green]")
            continue
        ports_ok = False
        for occupant in occupants:
            pid = str(occupant.pid) if occupant.pid is not None else "PID inconnu"
            console.print(f"[red]PORT {port_config.port} ({port_config.name}): CONFLICT[/red] — {occupant.process}, {pid}")

    if env_result.ok and ports_ok:
        console.print("[green]Vérifications `.env` et ports réussies.[/green]")
        return
    console.print("[red]Vérifications échouées. Corrige les éléments signalés puis relance `portctl check`.[/red]")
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
        if not typer.confirm(f"Envoyer SIGTERM au processus {occupant.pid} ?", default=False):
            continue
        try:
            terminate_process(occupant.pid)
        except PortInspectionError as exc:
            console.print(f"[red]Erreur :[/red] {exc}")
            raise typer.Exit(code=1) from None
        console.print(f"SIGTERM envoyé au processus {occupant.pid}.")
