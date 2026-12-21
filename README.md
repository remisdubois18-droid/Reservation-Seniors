# Activités Seniors

Application web de gestion des activités du **Service Seniors** d'une collectivité (Maison des Aînés, Université du
Temps de Vivre) : activités et séances, inscriptions et listes d'attente, pointage des présences (aussi sans réseau),
absences répétées, renouvellement annuel, statistiques et administration.

Pensée pour des agents peu à l'aise avec l'informatique, sur **tablette 10 pouces** en paysage (et sur PC) : un écran
pour un objectif, gros boutons, texte de 18 px, confirmation de chaque action importante. Issue de Rendevo, du même auteur, dont elle
reprend l'architecture, la sécurité et le style de code (sans dépendance technique).

Version : voir [`VERSION`](VERSION) · Historique : [`CHANGELOG.md`](CHANGELOG.md)

## En bref

| | |
|---|---|
| Pour les agents | Accueil « Activités du jour » et pointage (présent par défaut, hors connexion possible) ; calendrier de la semaine et séance en onglets (inscrits, liste d'attente, la séance) ; fiches des participants ; absences répétées ; personnes à contacter ; statistiques et export Excel. |
| Pour l'administration | « Je veux… » : collègues et droits par site, « Voir comme » un collègue ou un profil (aperçu en lecture seule), lien de pointage des intervenants extérieurs (sans compte), sites et lieux, activités, formules, paramètres, e-mails aux participants (lesquels, quand, copie, textes), journal, renouvellement de fin d'année, données personnelles. |
| Sécurité | Double authentification obligatoire, HTTPS, limitation des essais, sessions limitées, en-têtes stricts, aucune donnée personnelle dans les adresses, journal de toutes les actions sensibles. Connexion facultative par l'annuaire (LDAP) ou le compte Microsoft (OIDC). |
| Technique | Python 3.13 · Django 5.2 LTS · PostgreSQL 16/17 · gunicorn · nginx · timers systemd · Debian 13. Sans outil de compilation JavaScript, sans service tiers. |
| Qualité | plus de 600 tests (chaque règle RG-xx, DROIT-xx et MAIL-xx a les siens), 91 % de couverture, ruff, shellcheck, test de bout en bout du mode hors connexion. |

## Licence et propriété du code

**Activités Seniors appartient à son auteur. Ce n'est pas un logiciel libre**, il n'est pas publié et
il n'est pas cédé : tous droits réservés, sauf la licence d'utilisation **gratuite, durable et réservée à la
collectivité** (hébergement par la DSI, modification et maintenance par la DSI ou un prestataire, réception du code
source, qui reste confidentiel), sans droit de revente, de redistribution ni de partage avec un autre organisme. La
collectivité ne peut pas demander à l'auteur d'effacer le logiciel ; l'auteur reste libre de le proposer à d'autres
organismes. Les données appartiennent à la collectivité.

- Licence : [`LICENSE`](LICENSE) (`LicenseRef-ActivitesSeniors-Usage-Collectivite`)
- Convention de mise à disposition : [`docs/juridique/`](docs/juridique/)
- Composants tiers : [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)

Ces textes sont des projets, **à faire relire par le service juridique avant signature**.

## Démarrage rapide (développeur)

Prérequis : Python 3.13, PostgreSQL 16 ou 17 (avec sa bibliothèque cliente libpq5), git.

```bash
python3.13 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install -r requirements-dev.txt
export SENIORS_ENV=dev SENIORS_DB_HOST=localhost SENIORS_DB_USER=postgres SENIORS_DB_PASSWORD=postgres
createdb -h localhost -U postgres seniors
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo      # données 100 % fictives et comptes de démonstration
.venv/bin/python manage.py runserver      # http://localhost:8000
```

En développement, les e-mails sont écrits dans `var/mail/`. Sans `SENIORS_ENV`, l'application se considère en
production et refuse de démarrer sans clés secrètes.

```bash
SENIORS_ENV=test .venv/bin/python manage.py test --parallel 1   # tests
.venv/bin/ruff check .                                           # analyse statique
scripts/check_deploy.sh                                          # configuration de production
```

Conventions et pièges : [`docs/developpement.md`](docs/developpement.md).

## Structure du dépôt

```text
manage.py, seniors/   configuration (variables d'environnement), adresses, WSGI
core/                 SOCLE : modèle de données, droits (permissions.py), journal, services métier (services/),
                      charte et gabarit de base, service worker, commandes (seed_demo, envoyer_emails,
                      taches_quotidiennes, bascule_annuelle, purger_donnees)
accounts/             connexion, double authentification, annuaire (directory.py), compte Microsoft (oidc.py)
accueil/              activités du jour, pointage, hors connexion
activites/            calendrier de la semaine, séance en onglets, inscriptions, retraits
participants/         liste et fiche, adhésions, renouvellement, absences répétées, à contacter
statistiques/         statistiques et export .xlsx
administration/       « Je veux… » : comptes et droits, référentiels, paramètres, journal, RGPD
deploy/               assistant.sh, install.sh, regler-systeme.sh, regler-annuaire.sh, regler-ouverture.sh, regler-messagerie.sh, upgrade.sh,
                      rollback.sh, desinstaller.sh, systemd/, nginx/, env/
scripts/              backup.sh, restore.sh, build_release.sh (kit-RESSE-<version>.zip remis à la DSI),
                      mise-a-jour-automatique.sh, fabriquer-procedure-word.sh (procédure d'exploitation en Word, dossier/),
                      check_deploy.sh, manage.sh (seniors-manage), collecter-infos.sh, exporter-annuaire-conservatoire.sh,
                      seniors-fiche-infos.sh (fiche des valeurs propres à Montluçon, dans serveur/ du kit)
e2e/                  tests de bout en bout : pointage hors connexion, menu sur tablette, contrôle axe de 15 pages (Playwright)
outils/apercu/        aperçu navigable de l'application en un seul fichier HTML (hors archive de livraison)
docs/                 exigences, architecture, exploitation, utilisateurs, sécurité et RGPD, juridique
```

## Documentation

| Pour qui | Documents |
|---|---|
| Métier et projet | [Exigences, droits et fonctionnement retenu](docs/exigences.md) |
| Utilisateurs | [Guide de l'agent](docs/utilisateur/guide-agent.md) · [Guide de l'animateur](docs/utilisateur/guide-animateur.md) · [Guide de l'administrateur](docs/utilisateur/guide-administrateur.md) · [Guide du DPO](docs/utilisateur/guide-dpo.md) · [Fiche de l'intervenant extérieur](docs/utilisateur/fiche-intervenant.md) (aussi dans l'application, menu Aide) |
| DSI | [Installation](docs/exploitation/installation.md) · [Mise à jour et retour arrière](docs/exploitation/mise-a-jour.md) · [Sauvegarde et restauration](docs/exploitation/sauvegarde-restauration.md) · [Désinstallation](docs/exploitation/desinstallation.md) · [Tout effacer et réinstaller](docs/exploitation/repartir-de-zero.md) · [Configuration](docs/exploitation/configuration.md) · [Supervision](docs/exploitation/supervision.md) · [Annuaire LDAP](docs/exploitation/annuaire-ldap.md) · [Compte Microsoft](docs/exploitation/connexion-oidc.md) |
| RSSI, DPO | [Mesures de sécurité](docs/securite/mesures.md) · [Registre RGPD (modèle)](docs/securite/registre-rgpd.md) |
| Développeurs | [Architecture](docs/architecture.md) · [Guide du développeur](docs/developpement.md) |

## Livrer une version

```bash
# Mettre à jour VERSION et CHANGELOG.md, valider (git commit), puis :
scripts/build_release.sh       # dist/seniors-<version>.tar.gz + SHA256SUMS
```

Sur le serveur : `deploy/assistant.sh` (première fois, toutes les questions au début), `deploy/upgrade.sh` (mise à
jour) ou `deploy/desinstaller.sh` (tout effacer). Réglages séparés, mêmes noms que pour Rendevo : `deploy/regler-systeme.sh`
(système seul), `deploy/regler-annuaire.sh` (LDAP), `deploy/regler-ouverture.sh` (nom public, relais de la DSI, certificat),
`deploy/regler-messagerie.sh`.

## Signaler une faille de sécurité

N'ouvrez pas de ticket public : voir [SECURITY.md](SECURITY.md). Le contact de sécurité de la mairie est publié par le
site à l'adresse `/.well-known/security.txt`, une fois renseigné dans « Régler les paramètres ».

---
Usage interne.
