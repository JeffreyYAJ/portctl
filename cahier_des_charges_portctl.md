# Cahier des charges — `portctl`

## 1. Vision & Objectif du produit

**`portctl`** est une interface **CLI + TUI** (Terminal User Interface) destinée aux développeurs qui souhaitent lancer, superviser, valider et exposer leurs environnements de développement locaux en une seule commande.

### Problème résolu
Avant de commencer à coder, un développeur doit généralement ouvrir plusieurs terminaux (Docker Compose, `cloudflared`/`ngrok`, serveur local), vérifier qu'aucune variable d'environnement ne manque dans le fichier `.env`, et chercher quel processus bloque déjà un port (`8000`, `5432`, etc.). **`portctl`** centralise ces opérations dans un tableau de bord terminal léger et unifié.

---

## 2. Périmètre Fonctionnel (MVP vs V2)

| Module | MVP (Indispensable) | V2 (Évolutions futures) |
| :--- | :--- | :--- |
| **1. Preflight Check (`.env`)** | Compare `.env` avec `.env.example`. Signale les clés manquantes, vides ou dupliquées avant le lancement. | Validation par type/format (URL valide, port numérique, token non expiré). |
| **2. Gestion des Ports** | Détecte les conflits de ports avant le démarrage, affiche le PID/processus qui occupe le port et permet de le libérer (`kill`) proprement. | Réallocation automatique de port libre avec injection dynamique dans l'environnement. |
| **3. Services Docker** | Lit `docker-compose.yml` / `compose.yaml`. Permet de démarrer, arrêter, redémarrer les services et suivre leurs logs en temps réel. | Support multi-projets, profils Docker Compose et affichage CPU/RAM par conteneur. |
| **4. Tunnels locaux** | Ouvre et ferme un tunnel temporaire (via `cloudflared` ou `ngrok` déjà installé en local) et affiche/copie l'URL publique. | Serveur de relais intégré, historique des requêtes HTTP (*webhook inspector*). |
| **5. Interface (CLI & TUI)** | Commandes CLI rapides (`init`, `check`, `up`, `down`, `tunnel`, `free`) + écran TUI regroupant l'état du projet. | Thèmes personnalisables, raccourcis clavier configurables, notifications système. |

---

## 3. Spécification du Manifeste (`portctl.yaml`)

Chaque projet peut inclure un fichier léger `portctl.yaml` à sa racine pour déclarer les éléments à surveiller :

```yaml
project: mon-projet-api
env:
  file: .env
  template: .env.example
  required_keys:
    - DATABASE_URL
    - SECRET_KEY

compose:
  file: docker-compose.yml
  services: [db, redis, api]

ports:
  - name: API
    port: 8000
    auto_expose: false
  - name: PostgreSQL
    port: 5432

tunnel:
  provider: cloudflared # ou ngrok
  default_port: 8000
```

> **Mode auto-détection :** Si `portctl.yaml` est absent, l'outil doit automatiquement rechercher `.env.example` et `docker-compose.yml` / `compose.yaml` dans le répertoire courant.

---

## 4. Commandes CLI cibles

- `portctl init` : Génère un fichier `portctl.yaml` à partir de l'existant dans le dossier courant.
- `portctl check` : Exécute uniquement les vérifications (variables `.env`, disponibilité des ports, démon Docker actif) et renvoie un code de sortie `0` (OK) ou `1` (erreur).
- `portctl up` : Lance `check`, démarre les services Docker si nécessaire et ouvre la TUI.
- `portctl down` : Ferme tous les tunnels ouverts par `portctl` et stoppe les services Docker du projet.
- `portctl tunnel <port>` : Ouvre rapidement un tunnel temporaire sur un port donné sans lancer toute la TUI.
- `portctl free <port>` : Affiche le processus occupant le port et propose de le terminer.

---

## 5. Maquette logique de la TUI

Interface terminal en 3 zones principales avec navigation clavier (`↑/↓`, `Tab`, `r` restart, `t` tunnel, `k` kill port, `q` quit) :

```text
┌─ portctl : mon-projet-api ───────────────────────────────┐
│ ENV: [OK] 12/12 clés | DOCKER: [RUNNING] | TUNNEL: OFF   │
├─ SERVICES & PORTS ────────────────┬─ LOGS (api) ─────────┤
│ > ● api       :8000   [RUNNING]   │ [10:12] Server up    │
│   ● db        :5432   [HEALTHY]   │ [10:12] DB connected │
│   ○ redis     :6379   [STOPPED]   │                      │
│   ! worker    :9000   [CONFLICT]  │                      │
├─ TUNNEL ──────────────────────────┴──────────────────────┤
│ Aucun tunnel actif. Appuie sur [t] pour exposer :8000    │
└──────────────────────────────────────────────────────────┘
 [u]p  [d]own  [r]estart  [t]unnel  [c]heck  [q]uit
```

---

## 6. Exigences non fonctionnelles & Contraintes

1. **Zéro dépendance cloud obligatoire :** Tout fonctionne en local sous Linux (et macOS/Windows si possible). Les tunnels s'appuient sur des binaires déjà installés en local (wrapper léger).
2. **Faible empreinte mémoire :** Pas de démon lourd en arrière-plan ; l'état n'est maintenu que pendant la session active (avec un fichier *lock* temporaire pour suivre les tunnels actifs).
3. **Messages d'erreur actionnables :** Ne jamais afficher de stack trace brute. Si Docker n'est pas démarré ou si `cloudflared` manque, afficher la commande exacte pour corriger le problème.
4. **Sécurité :** Ne jamais afficher les *valeurs* des secrets `.env` dans la TUI ou les logs (afficher uniquement le nom des clés et leur statut `OK` / `MISSING` / `EMPTY`).

---

## 7. Choix de Stack Technique

### Option A — Python (`Typer` + `Textual` + `Rich`)
- **Avantages :** Développement très rapide, `Textual` offre une TUI moderne et riche, orchestration simple via `subprocess` (Docker, `ss`/`lsof`, `cloudflared`).
- **Inconvénient :** Distribution moins directe qu'un binaire unique (atténué avec `pipx` / `uv tool`).

### Option B — Go (`Cobra` + `Bubble Tea`)
- **Avantages :** Compile en un binaire statique unique et ultra-rapide, très faible consommation mémoire, standard de l'écosystème DevOps/CLI.
- **Inconvénient :** Courbe d'apprentissage un peu plus longue sur l'architecture Elm de Bubble Tea.