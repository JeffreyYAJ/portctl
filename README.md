# portctl

CLI/TUI locale pour vérifier et piloter un environnement de développement.

## État du projet

Le socle initial est en cours : le manifeste `portctl.yaml`, l'auto-détection des
fichiers conventionnels et la commande `init` sont disponibles. Les contrôles
`.env`, ports, Docker, tunnels et l'interface TUI seront ajoutés par étapes.

## Développement

Le projet utilise Python, `uv` et `pyproject.toml`.

- Installer les dépendances : `uv sync --group dev`
- Lancer les tests : `uv run pytest`
- Afficher l'aide : `uv run portctl --help`
- Générer le manifeste courant : `uv run portctl init`

La génération de manifeste ne copie aucune valeur depuis `.env.example` : seuls
les noms des clés sont conservés.
