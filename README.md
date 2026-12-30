# portctl

CLI/TUI locale pour vérifier et piloter un environnement de développement.

## Fonctionnalités MVP

- `init` génère `portctl.yaml` depuis `.env.example` et `docker-compose.yml` ou
	`compose.yaml`; `--force` remplace un manifeste existant.
- `check` vérifie les clés `.env`, les ports déclarés et le démon Docker.
- `up` lance les contrôles, démarre Compose, puis ouvre la TUI.
- `down` arrête les tunnels suivis par `portctl` et les services Compose.
- `tunnel <port>` ouvre un tunnel avec le fournisseur configuré, ou
	`cloudflared` par défaut.
- `free <port>` affiche le processus occupant le port et demande confirmation
	avant d'envoyer SIGTERM.

La TUI permet de rafraîchir l'état (`c`), démarrer (`u`), arrêter (`d`),
redémarrer le service sélectionné (`r`), ouvrir un tunnel (`t`) et libérer le
premier port en conflit (`k`).

Sans manifeste, `portctl` recherche automatiquement `.env.example`,
`docker-compose.yml` puis `compose.yaml`. Les tunnels sont des processus locaux
`cloudflared` ou `ngrok`; `portctl` n'installe ni ne contacte de service cloud
pour fonctionner, mais un tunnel ouvert rend explicitement le port choisi
accessible via une URL publique.

Les valeurs de `.env` ne sont pas incluses dans le manifeste, les contrôles ou
les erreurs. La TUI ne démarre pas de flux Docker brut et masque les logs par défaut pour éviter toute exposition de secrets. Aucun affichage interactif des logs Docker n’est activé tant qu’une politique d’accès explicite et vérifiable n’est disponible.

## Développement

Le projet utilise Python, `uv` et `pyproject.toml`.

- Installer les dépendances : `uv sync --group dev`
- Lancer les tests : `uv run pytest`
- Afficher l'aide : `uv run portctl --help`
- Générer le manifeste courant : `uv run portctl init`

La génération de manifeste ne copie aucune valeur depuis `.env.example` : seuls
les noms des clés sont conservés. En cas de port occupé, `portctl free` propose
un arrêt gracieux et ne tue jamais le processus sans confirmation.
