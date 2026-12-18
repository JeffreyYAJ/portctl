from pathlib import Path

import typer
from rich.console import Console

from portctl import __version__
from portctl.config import ConfigError, write_detected_manifest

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
