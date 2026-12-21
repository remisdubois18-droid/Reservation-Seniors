# Architecture

## 1. Vue d'ensemble

```text
 Tablettes (4G) / PC ──HTTPS──▶ nginx ──▶ gunicorn (127.0.0.1:8000) ──▶ Django ──▶ PostgreSQL (socket Unix)
                                  │                                        │
                                  └── /static/ (fichiers à empreinte)      ├── relais SMTP de la collectivité
                                                                           ├── annuaire LDAP (facultatif)
 timers systemd : e-mails (chaque minute), nuit (00 h 20), sauvegarde      └── Entra ID / OIDC (facultatif)
```

Variante, si la DSI publie le site par son relais (désactivée par défaut) : `Tablettes ──HTTPS──▶ relais de la DSI
(Nginx Proxy Manager, certificat public) ──HTTPS (certificat interne)──▶ nginx ──▶ gunicorn…` ; nginx du serveur ne
sert alors que le relais (`deploy/nginx/seniors-frontal.conf`). Liaison relais → serveur en HTTP (port 80) possible,
seulement sur un réseau dédié, isolé des postes. Pare-feu local facultatif (nftables, `./deploy/regler-ouverture.sh`).

Un seul serveur Debian 13. Aucun service tiers, aucun nuage, aucune bibliothèque JavaScript extérieure ni outil de
compilation : gabarits Django, une feuille de style et quelques scripts simples. Django parle à PostgreSQL par le
pilote `psycopg`, en pur Python, qui charge la bibliothèque cliente `libpq5` de Debian (paquet système installé par
`deploy/install.sh`, absent de l'archive de livraison).

## 2. Applications Django

| Dossier | Rôle |
|---|---|
| `seniors/` | Configuration (`settings.py` lit les variables d'environnement), adresses, WSGI. |
| `core/` | **Socle** : modèle de données (`models/`), droits (`permissions.py`), aperçu « Voir comme » en lecture seule (`voir_comme.py`), journal (`journal.py`), services métier (`services/`), intergiciels, charte (`charte.py`, `static/core/seniors.css`), gabarit de base, commandes (`seed_demo`, `envoyer_emails`, `taches_quotidiennes`…). |
| `accounts/` | Connexion des agents, double authentification (`totp.py`, `codes_secours.py`), annuaire (`directory.py`, seul fichier qui parle LDAP), compte Microsoft (`oidc.py`, seul fichier qui parle OIDC). |
| `accueil/` | Activités du jour, pointage, hors connexion (API JSON, page, écarts). |
| `activites/` | Calendrier de la semaine, séance en onglets, création de séances, parcours d'inscription, retraits. |
| `participants/` | Liste et fiche, adhésions, renouvellement, absences répétées, « À contacter ». |
| `statistiques/` | Calculs (`calculs.py`), écran, export `.xlsx` (`xlsx.py`, bibliothèque standard). |
| `administration/` | « Je veux… », comptes et droits, sites et lieux, intervenants et liens de pointage, référentiels, paramètres, e-mails aux participants (envoi, copie, délai du rappel, textes, lien d'annulation), journal, RGPD. |

Règle de dépendance : les vues appellent les **services** (`core/services/*.py`) qui portent les règles de gestion et
écrivent le journal ; les vues ne modifient jamais directement une inscription, un pointage ou un compte.

| Service | Règles |
|---|---|
| `inscriptions.py` | RG-01 à RG-11, RG-17 à RG-20, RG-22 (inscription, série, retrait, liste d'attente, passage automatique) |
| `pointage.py` | RG-12 à RG-16 |
| `absences.py` | RG-21 à RG-23 |
| `participants.py`, `annee.py`, `rgpd.py` | RG-24 à RG-26, droits des personnes |
| `conservation.py` | RG-27 : durées de conservation (séances sans les noms, fiches, adhésions, e-mails, journal des actions et des consultations, comptes et intervenants désactivés) |
| `effacements.py` | liste des fiches anonymisées gardée hors de la base, réappliquée après une restauration |
| `seances.py`, `emails.py` | séances (création, modification, annulation), file d'e-mails, confirmations et rappels, « À contacter » |
| `annulation.py` | annulation de sa venue par la personne avec le lien personnel de ses e-mails (page publique `participants/annulation.py`, `/annuler/<jeton>/` puis `/annuler/`), e-mail de confirmation |
| `lien_personnel.py` | lien personnel des e-mails : seul module qui crée, cherche ou remplace le lien (sel et empreinte en base, jeton refabriqué par `core/jetons.py` au moment de l'envoi) ; durée de validité (réglée par le DPO) ; échange du jeton contre une session, sans jeton dans l'adresse |
| `lien_pointage.py` | lien de pointage d'un intervenant extérieur, sans compte (page publique `accueil/lien.py`, `/pointage/<jeton>/`) : nouveau jeton à chaque envoi (empreinte seule en base), date de fin plafonnée, dernière utilisation, alerte au service si plus de la moitié d'absents |
| `comptes.py`, `hors_connexion.py` | comptes et droits ; pointage hors connexion |

## 3. Modèle de données

Toutes les entités exposées dans les adresses ont un identifiant interne non devinable (`uuid`). Les dates et heures
sont stockées en UTC et affichées en heure de Paris (`core/timeutils.py`).

```text
Ensemble (« site », adresse) ─< Activite >─< Formule   Agent (compte) ─< DroitSecteur (site | activité, niveau)
   └─<> Lieu (un ou plusieurs sites)        │          │    └── profil : ModeleDroits (préréglages modifiables)
              ├─ lieu_defaut, intervenant_defaut  Intervenant ─<> Activite (activités qu'il pointe : lien de pointage)
              └─< Seance (date, horaires, lieu, intervenant, capacité, statut)
                     ├─< Inscription (statut, position, série, retrait, justification) >── Participant
                     └── FeuillePointage ─< LignePointage ; ─< CorrectionPointage
Participant ─< Adhesion (année, formules, statut) ; ─< AContacter ; ─< SerieInscriptions
Evenement (journal) · Consultation (journal des consultations) · Parametres (une ligne) · ModeleEmail · EmailEnFile · EnvoiHorsConnexion · OuverturePointage
```

Contraintes en base : une seule inscription en cours par personne et par séance, une adhésion par personne et par
année, une ligne de pointage par personne et par feuille, heure de fin après l'heure de début.

## 4. Concurrence

Toute écriture sur les inscriptions d'une séance verrouille d'abord la ligne de la séance (`SELECT … FOR UPDATE`) :
deux agents qui prennent la dernière place en même temps ne peuvent pas dépasser la capacité ; le passage automatique
depuis la liste d'attente se fait dans la même transaction. Les envois hors connexion sont idempotents (identifiant
tiré par l'appareil, unique en base). L'envoi des e-mails verrouille chaque message (`skip_locked`).

## 5. Hors connexion (section 10)

| Élément | Rôle |
|---|---|
| `core/static/core/sw.js` (servi à `/sw.js`) | Service worker : garde les fichiers de l'application et la page `/accueil/hors-connexion/` ; sans réseau, cette page remplace toute page demandée. Message `garder-page` : recharge cette page (cookies du site, en-tête `X-Seniors-Automatique`) et la range seulement si la réponse est correcte et non redirigée. Message `oublier` (déconnexion) : abandonne une remise en cache encore en route et vide le cache. Aucune donnée de participant dans son cache. |
| `accueil/static/accueil/hors-connexion.js` | Sur toutes les pages : garde les séances du jour et les prénoms et noms des inscrits (`/accueil/hors-connexion/donnees/`, jamais de coordonnées) dans le stockage local ; après chaque rafraîchissement réussi, demande au service worker de remettre en cache la page hors connexion pour l'agent connecté (`garder-page`) ; file des pointages validés hors connexion ; bandeau ; envoi automatique (`/accueil/hors-connexion/envoyer/`, jeton CSRF frais) ; effacement après envoi et à la déconnexion (avertissement s'il reste des envois). Les éléments `[data-hors-ligne-seulement]` (bouton de l'Accueil) ne sont visibles que si `navigator.onLine` est faux. Page hors connexion : ordre et affichage des noms mémorisés par l'écran de pointage ; si le réseau est là, « Faire le pointage » mène à l'écran habituel `/accueil/pointage/<uuid>/` ; un pointage en cours de saisie n'est jamais redessiné. |
| `accueil/static/accueil/pointage.js` | Écran de pointage : le pointage validé part par `fetch` (formulaire et jeton CSRF), avec un délai d'attente de 15 s. Échec réseau ou délai dépassé (réseau faible resté « en ligne ») : le pointage va dans la file, comme hors connexion ; un double envoi est sans danger (« identique »). Les choix en cours (`sessionStorage`) ne sont effacés qu'après une réponse du serveur. Les messages de la page reçue sont recopiés pour la page suivante ; une page d'erreur (même en code 200) signale que rien n'est enregistré. Pointage validé entre-temps sur un autre appareil : le formulaire est renvoyé normalement pour afficher l'écran des différences. Session terminée : réponse 401 (en-tête `Accept`), l'avis de déconnexion reste affiché. Pendant l'envoi, les choix sont figés. Navigateur déjà hors ligne : file directe. Le service worker sert la page hors connexion en cache si le réseau ne répond pas en 5 s ; « Faire le pointage » n'y mène à l'écran en ligne qu'une fois le serveur joint. |
| `core/services/hors_connexion.py` | Réception : applique, ou constate « identique », ou garde les deux versions en cas d'écart (`EnvoiHorsConnexion`) ; l'agent choisit ensuite (`/accueil/ecarts-hors-connexion/`). |

À la déconnexion (« Quitter »), la page efface les données du mode hors connexion (séances du jour, noms, pointages en
attente — avec un avertissement s'il en reste), la session de l'onglet et le cache du service worker ; le serveur
renvoie `Clear-Site-Data: "cache"`. À la connexion suivante, le premier rafraîchissement des données du jour (ouverture
de l'Accueil) remet la page hors connexion en cache, pour le nouvel agent connecté (aussi après une session expirée
sans « Quitter »). Les préférences d'affichage du pointage (ordre, « Prénom Nom ») restent mémorisées
sur l'appareil, comme le demande l'écran 7.2. Toute page ouverte hors session (`core/static/core/seniors.js`) efface
aussi les noms des inscrits gardés sur l'appareil, sans toucher à la file des pointages non envoyés.

## 6. Tâches planifiées (timers systemd)

| Timer | Commande | Rôle |
|---|---|---|
| `seniors-emails.timer` (chaque minute) | `envoyer_emails` | Rappels dus avant les séances, puis file d'e-mails (participants, intervenants extérieurs et collègues : aucun e-mail ne part pendant une requête), nouvelles tentatives (5, 15, 60, 180, 720 min) puis échec. |
| `seniors-quotidien.timer` (00 h 20) | `taches_quotidiennes` | RG-17 (listes d'attente des séances passées), RG-26 (bascule du 1er janvier, rattrapée), RG-27 (conservation : 24 mois par défaut pour les participants ; autres durées réglées par le DPO), sessions expirées, liste des effacements. |
| `seniors-sauvegarde.timer` (01 h 30) | `scripts/backup.sh` | Copie de la base, gardée 35 jours. |

Après les tâches de la nuit et après la sauvegarde, `scripts/etat-supervision.sh` (root) écrit l'état du serveur lu par
l'outil de supervision (`/var/lib/seniors/etat-supervision.txt`). Les quatre unités de l'application ont
`OnFailure=seniors-alerte@%N.service` : en cas de panne, la commande `alerter_panne` écrit l'alerte dans le journal du
système et l'envoie par e-mail aux adresses réglées dans les paramètres (`docs/exploitation/supervision.md`).

## 7. Sécurité

Voir [`securite/mesures.md`](securite/mesures.md).
