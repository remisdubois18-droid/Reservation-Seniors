# Guide du développeur (reprise du projet)

## Démarrage

Prérequis : Python 3.13, PostgreSQL 16 ou 17 et sa bibliothèque cliente `libpq5` (paquet Debian ou Ubuntu, déjà
présent avec `postgresql` ou `postgresql-client`). Le pilote `psycopg` est en pur Python et charge cette bibliothèque :
si elle manque, Django s'arrête sur « Error loading psycopg2 or psycopg module » (plus haut dans la trace : « libpq
library not found »). Installer alors `libpq5` (`sudo apt install libpq5`), jamais `psycopg[binary]` : ses
bibliothèques natives sont exclues de l'archive de livraison (`requirements.in`).

```bash
python3.13 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install --require-hashes -r requirements-dev.txt
export SENIORS_ENV=dev SENIORS_DB_HOST=localhost SENIORS_DB_USER=postgres SENIORS_DB_PASSWORD=postgres
createdb -h localhost -U postgres seniors
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo        # données fictives, comptes et mots de passe (au hasard) affichés
.venv/bin/python manage.py runserver
```

Les comptes de démonstration demandent d'activer la double authentification à la première connexion (application
d'authentification sur un téléphone, ou outil `oathtool --totp -b <clé>`). Comme pour un vrai compte, il faut d'abord
ouvrir, dans le même navigateur, le lien d'activation que `seed_demo` affiche pour chaque compte (valable 3 jours).

## Contrôles avant chaque validation

```bash
SENIORS_ENV=test .venv/bin/python manage.py test --parallel 1
.venv/bin/ruff check .
.venv/bin/coverage run manage.py test --parallel 1 && .venv/bin/coverage report   # 85 % au moins
.venv/bin/shellcheck -x -P SCRIPTDIR scripts/lib/commun.sh deploy/*.sh scripts/*.sh
scripts/check_deploy.sh
.venv/bin/pip-audit -r requirements.txt
```

Tests de bout en bout dans Chromium (Playwright et axe-core, versions fixées dans `e2e/package.json` et
`e2e/package-lock.json`) : pointage hors connexion (`e2e/hors_connexion.js`), menu sur tablette à 800 px
(`e2e/menu_tablette.js`), contrôle axe de 15 pages à 1280 et 800 px (`e2e/accessibilite.js`), écran « Session
terminée » d'une page laissée ouverte, avec la fenêtre « Votre session va se fermer » deux minutes avant la fermeture
par le serveur (`e2e/fin_de_session.js`, script commun `core/static/core/fin-de-session.js`), tablette partagée
(« Quitter » sans réseau, date limite, pointage d'une collègue : `e2e/tablette_partagee.js`, données fictives
préparées par `e2e/tablette_partagee_donnees.py`). Ils préparent eux-mêmes leurs données et leurs sessions :
`manage.py preparer_e2e` (copie locale ou intégration continue seulement, sur une base locale dédiée `seniors_e2e`)
crée deux séances du jour commencées et ouvre les sessions par une vraie connexion (mot de passe, puis code). Mode
d'emploi en tête de chaque fichier.

Essai de charge (poste de développement seulement, base locale dédiée `seniors_charge`) : `loadtest/charge.py`
reprend les mesures de l'audit sur 3 000 personnes, 3 439 séances et 59 000 inscriptions (temps et nombre de
requêtes des pages principales), fait ouvrir les pages par 20 agents en même temps, et vérifie avec de vrais fils
d'exécution la dernière place et l'envoi hors connexion reçu en double. Mode d'emploi en tête du fichier ; la suite de
tests le lance à très petite échelle (`core/tests/test_essai_charge.py`). Les tests de concurrence à deux connexions
sont dans `core/tests/test_concurrence.py`.

Les mêmes contrôles tournent dans l'intégration continue (`.github/workflows/ci.yml`) à chaque envoi sur GitHub et
sur chaque demande de fusion (onglet Actions) : une version ne se livre que si elle y passe. Les cinq tests de bout
en bout y tournent aussi (travail « e2e »), avec les données de démonstration et `preparer_e2e`.

Le socle de sécurité (connexion Microsoft, annuaire, double authentification, chiffrement, scripts) est le même que
celui de Rendevo : toute correction se note dans `docs/securite/socle-commun-rendevo.md` et dans le journal des
modifications, avec la mention « Socle commun : à reporter dans Rendevo ».

## Conventions

- **Français** partout (code métier, interface, documentation). Lignes de 120 caractères au plus.
- **Heure** : jamais `datetime.now()` ni `date.today()` ; toujours `core.timeutils` (les tests figent l'heure avec
  `core.tests.fabriques.TestAvecHeure`).
- **Droits** : toute vue passe par `request.droits` (`core/permissions.py`) ou `@exige(...)`. Ajouter un écran =
  ajouter la règle dans `Droits`, l'entrée de menu si besoin, et un test par profil.
- **Règles métier** : dans `core/services/`, jamais dans les vues ; chaque action sensible appelle
  `core.journal.noter` (sans nom de participant dans le texte : la personne est reliée par `participant`).
- **Tests** : nommés avec l'identifiant de la règle (`test_rg14_…`, `test_droit_04_…`) ; fabriques dans
  `core/tests/fabriques.py`.
- **Interface** : aucun style ni script en ligne (politique de sécurité du contenu) ; couleurs d'activité par classe
  `c-<couleur>` ; choix en boutons (`core/_choix.html`) ; toute action importante a une confirmation (page serveur,
  ou formulaire `data-confirmer="…"` qui ouvre la fenêtre commune).
- **Noms, dates, boutons, tailles** (cohérence des écrans) :
  - Noms de personnes : « NOM Prénom » (nom en capitales) dans les listes triées par nom, filtre `|nom_liste` ;
    « Prénom Nom » dans une phrase, filtre `|nom_phrase` (ou `nom_affiche`). Au pointage, l'agent choisit l'ordre
    d'affichage sur sa tablette.
  - Dates : une seule forme courte dans les listes, « mar. 22 déc. », filtre `|date_courte` ; la forme longue
    (`|date_longue`, `|date_texte`) sert aux titres et aux phrases.
  - Boutons : une seule couleur (`btn-primary`) pour enregistrer ou valider ; `btn-red` seulement pour ce qui
    supprime ou rend inutilisable, y compris dans la confirmation (`data-confirmer-classe="btn-red"`) ; `btn-quiet`
    pour sortir sans rien faire, libellé « Ne pas enregistrer » (jamais « Annuler », réservé à ce qui annule une
    séance, une venue ou un renouvellement). Sortie à gauche, validation à droite (`form-foot`).
  - Tailles de texte (`core/static/core/seniors.css`) : 16, 18, 20, 24, 30, 34 et 44 px, rien en dessous de 16 px ;
    capitales espacées seulement pour les sur-titres décoratifs (`.eyebrow`).
  - Listes de personnes : pages de 50 ou recherche faite par le serveur à partir de 2 lettres
    (`core/recherche.py`), toujours après le filtre de droits de l'agent.
- **Formulaires dont tous les champs sont facultatifs** : `Form(request.POST if request.method == "POST" else None)`
  (un `request.POST` vide est « faux »).
- **Dépendances** : bornes dans `requirements.in`, puis
  `pip-compile --generate-hashes --strip-extras --allow-unsafe -o requirements.txt requirements.in` ; mettre à jour
  `THIRD-PARTY-NOTICES.md`. Outils de développement : bornes dans `requirements-dev.in`, puis
  `pip-compile --generate-hashes --strip-extras --allow-unsafe -o requirements-dev.txt requirements-dev.in` (à refaire
  aussi après un changement de `requirements.txt`, dont il reprend les versions).
- **Intégration continue** (`.github/workflows/ci.yml`) : actions et image épinglées par leur empreinte, avec la
  version en commentaire (`uses: actions/checkout@<empreinte> # v4.4.0`) ; jamais une étiquette seule.

## Ajouter un champ à la fiche participant

À valider d'abord avec le délégué à la protection des données (minimisation). Puis : `core/models/participants.py`,
migration, `participants/forms.py` (`FicheForm`), `core/services/participants.py` (`CHAMPS_FICHE`),
`core/services/rgpd.py` (export et anonymisation), gabarit de la fiche, `docs/securite/registre-rgpd.md`.

## Aperçu navigable (relecture sans serveur)

`outils/apercu/fabriquer.sh` produit `dist/apercu-activites-seniors.html`, un seul fichier qui montre l'application
telle qu'elle tourne en local : la page de connexion (page d'accueil du site, écran de départ), les écrans des quatre
profils de démonstration avec compte, ce que voit une participante (exemples d'e-mails reçus, page personnelle
d'annulation), ce que voit une intervenante extérieure avec son lien de pointage et des
exemples d'états après une action (récapitulatifs, séance annulée, « à contacter », annulation à qualifier…). Il s'ouvre dans un navigateur récent, sans
serveur ; les remarques saisies dans l'aperçu se copient ou se téléchargent. Le script crée une base séparée
`seniors_apercu` (la base de développement n'est pas touchée) et fige l'horloge au jeudi de la semaine en cours, à
10 h 15 (autre heure : `outils/apercu/fabriquer.sh 15:30`). Le dossier `outils/` n'est pas dans l'archive de livraison.

## Livrer une version

L'archive de livraison n'est pas un dépôt git (le dépôt de l'auteur n'est pas remis). Pour reprendre le code à partir
d'une archive, créer d'abord un dépôt git privé, sans les roues, dans un espace à accès restreint de la collectivité,
jamais public (article 5.3 de la licence) :

```bash
tar xzf seniors-<version>.tar.gz && cd seniors-<version>
rm -rf wheels && git init && git add -A && git commit -m "Version <version> remise par l'auteur"
```

1. **Relire les guides à chaque version** (`docs/utilisateur/` : agent, animateur, administrateur, DPO, fiche de
   l'intervenant extérieur) en les comparant aux écrans : noms des boutons, des menus et des tâches de « Je veux… »,
   droits de chaque rôle. Ces fichiers sont la seule source de l'aide du menu **Aide** : on les corrige là, jamais
   ailleurs. `core/tests/test_aide.py` vérifie que chaque page de l'aide se construit.
2. Mettre à jour `VERSION` et `CHANGELOG.md`, valider (`git commit`).
3. Mettre à jour la procédure d'exploitation (`docs/exploitation/dossier-exploitation.md` : ligne
   `version-document`, tableau des versions, section 1) ; `core/tests/test_kit.py` vérifie qu'elle cite les messages
   des scripts tels quels.
4. `scripts/build_release.sh` → dans `dist/` : `seniors-<version>.tar.gz` (code, roues vérifiées),
   `seniors-<version>-source.tar.gz`, `SHA256SUMS` et **le kit à remettre**, `kit-RESSE-<version>.zip`, rangé en
   `serveur/` et `documentation/` comme celui de Rendevo (avec la
   procédure en Word : pandoc et python-docx sur le poste ; sinon `--sans-procedure`, kit à ne pas remettre).
5. Sur le serveur : partie A de la procédure (`bash Seniors-mise-a-jour-application-<version>.sh`, puis, quand on le décide,
   `bash Seniors-mise-a-jour-systeme-<version>.sh`), ou
   `deploy/upgrade.sh` (voir `docs/exploitation/mise-a-jour.md`).

## Pièges connus

- `select_for_update()` avec `select_related` sur une clé étrangère facultative : utiliser `of=("self",)`.
- Deux `Count` sur deux relations différentes dans une même requête : `distinct=True`, sinon les nombres se
  multiplient.
- Les tests qui avancent l'heure de plus d'une heure doivent reconnecter le client (déconnexion après inactivité).
