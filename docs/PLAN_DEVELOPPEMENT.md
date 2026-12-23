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

### Plan d'action issu de l'audit — à réaliser avant la validation du MVP

L'audit initial est terminé : le dépôt est propre, les 27 tests passent et `portctl --help` expose les six commandes prévues. Ces résultats constituent une référence, pas une validation complète du MVP. Les actions ci-dessous sont ordonnées par priorité ; chacune doit être réalisée et validée avant de passer à la suivante. Elles précisent les contrôles généraux des étapes 1 à 7 ci-dessous.

#### Action A — Confiner les chemins du manifeste

**État : terminé.** Les chemins `.env`, `.env.example` et Compose sont résolus et confinés à la racine du projet, y compris lors de l’auto-détection et aux frontières des services. Cette action avait ajouté des tests de chemin et porté la suite à 38 tests verts.

**But :** empêcher qu'un manifeste fasse lire des fichiers ou pilote une stack Compose hors du projet courant.

- Valider `env.file`, `env.template` et `compose.file` après résolution par rapport à la racine du projet.
- Refuser les chemins absolus, les chemins qui remontent au-dessus de la racine et les liens symboliques qui aboutissent hors du projet.
- Retourner une erreur utilisateur sûre qui nomme le champ invalide sans afficher de contenu de fichier.
- Ajouter des tests pour chemins relatifs normaux, `..`, chemins absolus, liens symboliques sortants, et confirmer que `check`, `up` et `down` ne lisent ni ne pilotent de ressource externe.

**Fichiers concernés :** `src/portctl/config.py`, `src/portctl/services/env_check.py`, `src/portctl/services/docker.py`, `tests/test_config.py`, `tests/test_env_check.py`, `tests/test_docker.py`, `tests/test_cli.py`.

**Critères d'acceptation :** aucun chemin fourni par le manifeste ne peut sortir de la racine du projet ; les erreurs sont actionnables et aucun fichier externe n'est lu ou transmis à Docker Compose.

#### Action B — Rendre l'arrêt de processus sûr face aux courses de PID

**État : terminé.** `free` et la TUI recapturent le port après confirmation et comparent PID/nom ; l’identité de démarrage est revérifiée juste avant SIGTERM. Sous Linux, l’identité inclut le boot ID et le temps de démarrage `/proc`, puis le signal passe par un pidfd quand disponible. Les tunnels enregistrent cette identité et refusent les anciennes entrées actives qui n’en ont pas. Les tests de courses et de PID recyclés sont simulés ; aucun processus réel n’a été arrêté. Après cette action, la suite complète comptait 51 tests verts.

**But :** ne jamais envoyer un signal à un processus différent de celui que l'utilisateur a confirmé ou que `portctl` a démarré.

- Pour `free`, réinspecter le port après confirmation et juste avant le signal ; refuser l'action si le PID ou le processus ne correspond plus à l'inspection initiale.
- Pour les tunnels, enregistrer une identité de processus vérifiable (au minimum fournisseur, PID et identité de démarrage disponible sur la plateforme) et la revérifier avant tout signal.
- Si l'identité ne peut pas être vérifiée de façon fiable sur une plateforme, refuser l'arrêt automatique et expliquer comment intervenir manuellement.
- Ajouter des tests pour PID disparu, PID réutilisé, processus remplacé entre confirmation et signal, processus inattendu portant le même nom, refus de permission et arrêt gracieux.

**Fichiers concernés :** `src/portctl/services/ports.py`, `src/portctl/services/tunnels.py`, `src/portctl/cli.py`, `src/portctl/tui/app.py`, `tests/test_ports.py`, `tests/test_tunnels.py`, `tests/test_cli.py`, `tests/test_tui.py`.

**Critères d'acceptation :** aucun signal n'est envoyé sans vérification juste avant l'action ; un changement d'identité entraîne un refus sûr ; les tests ne tuent jamais de processus réel.

#### Action C — Normaliser toutes les erreurs d'inspection des ports

**État : terminé.** `ss` et `lsof` convertissent délais, permissions, erreurs système et codes non nuls en `PortInspectionError` sans exposer `stderr`. L’absence des deux outils reste distincte d’un port libre ; le code de retour `1` de `lsof` sans erreur est accepté comme absence d’écouteur. Des tests vérifient également `check` en échec et l’état TUI `UNKNOWN`. Suite complète : 63 tests verts. Prochaine action : **Action D — Fermer les lacunes du preflight `.env`**.

**But :** garantir des erreurs utilisateur propres pour `ss` comme pour son repli `lsof`.

- Convertir les délais dépassés, permissions refusées, outils absents et erreurs système en `PortInspectionError` avec une indication de correction.
- Préserver la distinction entre port libre et échec d'inspection : une erreur ne doit jamais être présentée comme un port libre.
- Tester chaque cas pour `ss` et `lsof`, y compris l'absence des deux outils et les codes de retour pertinents.

**Fichiers concernés :** `src/portctl/services/ports.py`, `src/portctl/cli.py`, `src/portctl/tui/app.py`, `tests/test_ports.py`.

**Critères d'acceptation :** aucune exception brute ou stack trace n'est présentée à l'utilisateur ; la CLI retourne un code non nul et la TUI affiche un état `UNKNOWN` explicite en cas d'échec.

#### Action D — Fermer les lacunes du preflight `.env`

**État : terminé.** Le parseur remonte les numéros des lignes mal formées sans conserver leur contenu ; les doublons sont détectés dans `.env` comme dans `.env.example`. Les erreurs de permission et d’encodage sont converties en messages sûrs. Des tests vérifient l’absence de valeurs dans les résultats, la CLI et les messages TUI. Suite complète : 71 tests verts. Prochaine action : **Action E — Fixer une politique sûre pour les logs Docker**.

**But :** rendre le résultat déterministe pour les fichiers absents, illisibles, mal formés et contenant des doublons.

- Détecter les lignes mal formées et les signaler sans jamais inclure leur valeur dans l'erreur.
- Vérifier le comportement pour permissions insuffisantes, erreur d'encodage, doublons dans le modèle et doublons dans `.env`.
- Confirmer que seules les clés et leur statut sont exposés dans CLI, TUI et logs.

**Fichiers concernés :** `src/portctl/services/env_check.py`, `tests/test_env_check.py`, `tests/test_log_redaction.py`, `tests/test_cli.py`, `tests/test_tui.py`.

**Critères d'acceptation :** chaque anomalie est signalée de façon déterministe ; aucune valeur d'environnement n'apparaît dans les résultats, erreurs ou sorties testées.

#### Action E — Fixer une politique sûre pour les logs Docker

**But :** aligner le comportement réel sur l'exigence « ne jamais afficher les valeurs de secrets » sans présenter une redaction partielle comme une garantie.

- Considérer les logs de services comme des données non fiables : par défaut, ne pas afficher de logs Docker bruts tant qu'une politique ne peut pas satisfaire l'exigence de confidentialité.
- Si l'affichage des logs est conservé comme option, la rendre explicitement activable par l'utilisateur, l'accompagner d'un avertissement visible et documenter précisément les limites de redaction.
- Tester les valeurs dotenv exactes, échappées, répétées, les fichiers `.env` absents/illisibles et les logs qui contiennent des données sensibles.
- Mettre à jour le README et les textes TUI pour qu'ils ne promettent pas une protection absolue non démontrée.

**Fichiers concernés :** `src/portctl/services/env_check.py`, `src/portctl/tui/app.py`, `tests/test_log_redaction.py`, `tests/test_tui.py`, `README.md`.

**Critères d'acceptation :** le mode par défaut respecte l'exigence de confidentialité ; un `.env` illisible ne provoque jamais l'affichage de logs bruts ; documentation, interface et tests décrivent le même comportement.

#### Action F — Fiabiliser `up` et terminer les parcours CLI/TUI

**But :** rendre les opérations prévisibles, cohérentes et testées de bout en bout sans dépendre d'un démon Docker réel.

- Rendre `up` idempotent : un second lancement ne doit pas échouer à cause des ports publiés par les services du projet ; distinguer ces ports des conflits externes ou définir une stratégie équivalente testée.
- Quand la sélection d'un service change dans la TUI, arrêter proprement l'ancien flux de logs et suivre le service sélectionné.
- Afficher les ports publiés par Compose quand ils sont disponibles dans l'état des services.
- Demander confirmation avant les actions destructrices de la TUI, notamment `down`, et vérifier les codes de sortie de `check` (`0` succès, `1` échec).
- Ajouter des tests CLI/TUI avec dépendances simulées pour `check`, `up`, `down`, confirmations, erreurs Docker, rafraîchissement, sélection de service et fermeture des processus de logs.

**Fichiers concernés :** `src/portctl/cli.py`, `src/portctl/services/docker.py`, `src/portctl/tui/app.py`, `tests/test_cli.py`, `tests/test_docker.py`, `tests/test_tui.py`.

**Critères d'acceptation :** les parcours spécifiés sont couverts par des tests automatisés ; `up` peut être relancé sans faux conflit ; les flux de logs précédents sont terminés ; aucune action destructive TUI ne part sans confirmation.

#### Action G — Valider la livraison du MVP

**But :** établir un état final reproductible après les actions A à F.

- Exécuter `uv run pytest`, `uv run portctl --help` et vérifier l'installation éditable dans l'environnement du projet.
- Relire le diff, inspecter les sorties utilisateur et vérifier qu'aucun secret ou artefact temporaire n'a été ajouté.
- Tester séparément les intégrations réelles disponibles (Docker, `ss`/`lsof`, binaire de tunnel) et noter celles qui n'ont pas pu être vérifiées.
- Mettre à jour README et plan avec les résultats, limites et dépendances constatées.

**Critères d'acceptation :** suite complète verte, aide et installation vérifiées, diff limité aux actions validées et limites des intégrations réelles clairement documentées.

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

Le MVP possède déjà une implémentation initiale et une suite de tests. L'audit de départ a été effectué : l'arbre Git était propre, `uv run pytest` a réussi (27 tests) et `uv run portctl --help` a affiché les six commandes. **Les Actions A à D sont terminées** ; la suite complète compte maintenant 71 tests verts. La prochaine est **l'Action E — Fixer une politique sûre pour les logs Docker**. Les étapes 1 à 7 ci-dessous restent la grille de vérification fonctionnelle globale ; elles ne remplacent pas les critères détaillés des actions A à G.
