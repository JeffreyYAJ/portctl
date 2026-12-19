# Démarche de développement — `portctl`

## Objectif de ce document

Ce plan fixe un ordre de travail vérifiable pour éviter les modifications improvisées. On traite une étape à la fois, on valide le résultat avant de passer à la suivante et on reste strictement dans le MVP défini par [cahier_des_charges_portctl.md](cahier_des_charges_portctl.md).

Le dépôt contient déjà une première implémentation du MVP. **La prochaine action est donc de l’auditer et de confirmer son état, pas de réécrire les modules au hasard.** Aucun changement de code ne commence sans objectif précis, critères d’acceptation et tests ciblés.

## Règles de travail

Pour chaque étape :

1. Décrire le besoin et les fichiers concernés avant de modifier quoi que ce soit.
2. Définir les critères d’acceptation et les tests associés.
3. Examiner l’état Git et les changements déjà présents pour ne pas écraser le travail en cours.
4. Effectuer un changement cohérent, limité à une étape.
5. Lancer les tests ciblés, puis la suite complète si le changement les affecte.
6. Relire le diff, vérifier les messages d’erreur et rechercher toute fuite de valeurs `.env`.
7. Présenter le résultat, les limites et les tests ; attendre la validation avant d’entamer une nouvelle étape.

Ne pas ajouter de fonctionnalités V2. Ne pas modifier directement le contenu interne de `.git/`. Ne pas créer de commit, pousser une branche ou réécrire l’historique sans demande explicite.

## Étapes

### Étape 0 — Établir le point de départ

**But :** savoir précisément quel code et quels changements sont présents avant de poursuivre.

- Lire le cahier des charges, le README et l’arborescence.
- Contrôler `git status` et le diff sans réinitialiser ni écraser de changements existants.
- Installer l’environnement déclaré par `pyproject.toml` avec `uv` si nécessaire.
- Lancer la suite de tests existante et noter le résultat comme référence.

**Validation attendue :** état Git compris, tests de référence connus et aucun changement utilisateur supprimé.

### Étape 1 — Auditer le socle et le manifeste

**But :** confirmer que la configuration chargée depuis `portctl.yaml` et l’auto-détection sont cohérentes.

- Vérifier les champs et valeurs invalides du manifeste.
- Vérifier la détection de `.env.example`, `docker-compose.yml` et `compose.yaml`.
- Vérifier que `init` ne remplace jamais un manifeste existant sans `--force`.
- Contrôler la qualité des erreurs utilisateur et l’absence de valeurs `.env` dans les sorties.

**Critères d’acceptation :** parsing sûr, erreurs actionnables, auto-détection testée, aucune valeur d’environnement copiée dans le manifeste généré.

### Étape 2 — Vérifier les variables d’environnement

**But :** fournir un preflight fiable pour `.env` et `.env.example`.

- Vérifier les statuts `OK`, `MISSING` et `EMPTY`.
- Détecter les clés dupliquées.
- Tester les fichiers absents, illisibles et les lignes mal formées.
- Vérifier qu’aucune valeur n’apparaît dans la CLI, la TUI, les erreurs ou les logs.

**Critères d’acceptation :** résultats déterministes et tests couvrant chaque statut ; les sorties ne contiennent que les noms de clés et leur état.

### Étape 3 — Vérifier les conflits de ports

**But :** identifier les ports TCP occupés et proposer une libération explicite.

- Tester la détection sur Linux avec `ss` et le repli `lsof`.
- Vérifier le PID et le nom du processus lorsque le système les rend accessibles.
- Tester port libre, port occupé, outils absents et permissions insuffisantes.
- Vérifier que `free` demande une confirmation et envoie uniquement un signal gracieux après accord.

**Critères d’acceptation :** aucun processus n’est arrêté sans consentement ; les erreurs indiquent une action corrective ; les ports hors plage sont refusés.

### Étape 4 — Vérifier Docker Compose

**But :** piloter uniquement le projet Compose local déclaré ou détecté.

- Vérifier la disponibilité du client Docker et du démon.
- Tester statut, démarrage, arrêt, redémarrage et suivi des logs.
- Simuler les erreurs de démon arrêté, plugin Compose absent, fichier manquant et permissions refusées.
- S’assurer que les erreurs Docker brutes ne sont pas exposées et que les logs visibles sont filtrés.

**Critères d’acceptation :** commandes passées sans shell, actions limitées au fichier Compose du projet, messages actionnables et tests sans dépendre d’un démon réel.

### Étape 5 — Vérifier les tunnels locaux

**But :** gérer des processus `cloudflared` ou `ngrok` démarrés localement par `portctl`.

- Vérifier l’absence du binaire, le démarrage, l’extraction de l’URL et l’arrêt.
- Vérifier que le fichier de suivi est limité au projet et protégé contre la lecture par d’autres utilisateurs.
- Ne jamais arrêter un PID recyclé ou un processus qui n’est pas le fournisseur attendu.
- Vérifier le nettoyage si le démarrage ou l’écriture du suivi échoue.
- Afficher clairement que l’URL rend le port accessible publiquement.

**Critères d’acceptation :** aucun service cloud n’est requis par `portctl` lui-même ; seuls les tunnels enregistrés par le projet sont arrêtés ; les échecs ne laissent pas de processus orphelin.

### Étape 6 — Vérifier l’orchestration CLI et la TUI

**But :** relier les fonctionnalités sans dupliquer la logique métier.

- Vérifier les commandes `init`, `check`, `up`, `down`, `tunnel <port>` et `free <port>`.
- Vérifier que `check` retourne `0` en cas de succès et `1` en cas d’échec.
- Vérifier que `up` contrôle l’environnement avant de démarrer Compose puis ouvre la TUI.
- Vérifier les raccourcis clavier, le rafraîchissement, les états, les logs filtrés et les confirmations destructrices.
- Vérifier que `down` ne ferme que les tunnels suivis et les services du projet.

**Critères d’acceptation :** parcours testés par tests automatisés ; erreurs présentées proprement ; aucune stack trace brute destinée à l’utilisateur.

### Étape 7 — Vérification finale et livraison

**But :** confirmer que le MVP est utilisable et documenté.

- Exécuter `uv run pytest` et corriger toute régression liée au travail effectué.
- Vérifier `uv run portctl --help`, l’installation éditable et les instructions du README.
- Examiner le diff complet, les fichiers ajoutés et les éventuels secrets ou artefacts générés.
- Si un test réel est possible, le faire séparément et annoncer les dépendances requises (Docker ou binaire de tunnel).
- Présenter les résultats et les limites ; attendre l’accord avant toute action Git de publication.

**Validation attendue :** tests verts, diff limité au périmètre accepté, documentation à jour et aucune publication Git non autorisée.

## Discipline Git

- Avant chaque étape : inspecter `git status` et ne jamais jeter les modifications préexistantes.
- Garder chaque étape dans un diff cohérent et révisable.
- Après les tests : examiner le diff et confirmer quels fichiers ont changé.
- Un commit par jalon validé est préférable, avec un message décrivant le changement ; le commit reste soumis à l’accord explicite de l’utilisateur.
- Ne jamais faire de `push`, `reset --hard`, `checkout` destructif ou réécriture d’historique sans instruction explicite.

## État actuel

Le MVP possède déjà une implémentation initiale et une suite de tests. La première tâche selon cette démarche est **l’Étape 0 : vérifier l’état Git et relancer les tests**, puis **l’Étape 1 : auditer le socle existant**. Les étapes suivantes servent de grille de vérification et de progression, pas d’autorisation à réécrire les composants déjà présents.
