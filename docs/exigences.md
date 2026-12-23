# Exigences et règles de gestion

Ce document décrit les écrans et les règles de gestion de cette version. Chaque règle **RG-xx** et chaque règle de droits
**DROIT-xx** est prouvée par au moins un test automatique portant son identifiant dans son nom
(`test_rg09_…`, `test_droit_04_…`). Les réglages par défaut et les choix qui complètent le cahier des charges sont
en section 5 (« Fonctionnement retenu »).

Lancer les tests d'une règle : `SENIORS_ENV=test .venv/bin/python manage.py test -k rg09`.

## 1. Écrans retenus

| Écran | Choix d'interface | Où |
|---|---|---|
| 7.1 Accueil « Activités du jour » | Avec le choix du jour (bandeau des jours de la semaine) | `accueil/views.py` (`jour`) |
| 7.2 Pointage | Présent par défaut, deux boutons par ligne, barre fixe, confirmation | `accueil/views.py` (`pointage`), `accueil/static/accueil/pointage.js` |
| Page d'accueil du site | La connexion (`/`) : rien n'est accessible sans compte ; aucun compte ne se crée depuis le site (un administrateur crée les comptes ; le premier par la commande `createadmin` à l'installation). | `seniors/urls.py`, `core/middleware.py` |
| 7.3 Activités | Calendrier de la semaine ; l'agent inscrit (pas d'espace usager). Seule exception : la page personnelle d'annulation ouverte par le lien des e-mails (section 11 ci-dessous). | `activites/views.py` (`semaine`, `inscrire_*`) |
| 7.4 Gestion d'une séance | Onglets : Inscrits, Liste d'attente, La séance. « Modifier la séance » et « Annuler la séance » sont aussi visibles au-dessus des onglets pour une séance à venir. | `activites/views.py` (`seance`) |
| 7.5 Participants | Liste et fiche ; absences répétées en liste simple | `participants/views.py` |
| 7.6 Statistiques | Questions et réponses + une carte par activité ; export Excel | `statistiques/` |
| 7.7 Administration | « Je veux… », rangé en thèmes (Équipe et accès, Activités et lieux, Participants, E-mails et réglages, Suivi) ; un thème sans action autorisée est masqué | `administration/views.py` (`accueil`) |
| Sites et lieux | Deux niveaux : le **site** (Maison des Aînés, Université du Temps de Vivre, site extérieur ; adresse facultative ; mot « ensemble » du cahier des charges) regroupe les activités et sert aux droits et aux statistiques ; le **lieu** (salle, parc…) est rattaché à un ou plusieurs sites ; son nom est unique dans chaque site, pas d'un site à l'autre (deux « Salle 1 » de deux sites sont deux lieux distincts ; un lieu partagé est un seul lieu à plusieurs sites). Pour une activité ou une séance, seuls les lieux de son site sont proposés. Les participants voient « salle – site, adresse ». | `administration/views_referentiels.py` (`sites`), `administration/tests/test_sites.py` |

Principes d'interface appliqués partout : texte de base 18 px, zones tactiles d'au moins 48 px, contrastes AA,
choix en boutons (aucun menu déroulant), aucun défilement horizontal, aucune action au survol, confirmation de toute
action importante et message court de réussite, menu limité aux fonctions autorisées, mention « Usage interne ».

## 2. Règles de gestion

### 8.1 Inscription

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-01 | Seul un agent inscrit ; fiche et adhésion active pour l'année de la séance. | `core/services/inscriptions.py` (`motif_inegibilite`) | `test_rg01_*` |
| RG-02 | La formule du participant doit être autorisée pour l'activité, sinon message clair. | idem | `test_rg02_*` |
| RG-03 | Capacité fixe jamais dépassée ; séance complète → liste d'attente à la suite. Verrou sur la séance (`SELECT … FOR UPDATE`). | `inscrire`, `_creer` | `test_rg03_*`, `test_rg14_capacite_*` |
| RG-04 | Pas deux séances qui se chevauchent ; contrôle à l'inscription et au passage automatique. | `conflit_horaire` | `test_rg04_*`, `test_rg18_*` |
| RG-05 | Liste d'attente possible sur plusieurs séances. | — | `test_rg05_*` |

### 8.2 Inscription répétée

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-06 | « Inscrire chaque semaine » : même activité, même jour, même heure, jusqu'au 31/12 ou une date choisie ; récapitulatif (inscrit / en attente / conflit) avant confirmation. | `prevoir_serie`, `inscrire_serie` | `test_rg06_*` |
| RG-07 | Retirer une seule séance ou toute la série (à partir d'une séance). | `retirer`, `retirer_serie` | `test_rg07_*` |

### 8.3 Retrait et absence justifiée

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-08 | Retrait au moins 24 h avant (paramètre) : justifié d'office, pas d'absence. | `est_tardif`, `retirer` | `test_rg08_*` |
| RG-09 | Retrait à moins de 24 h : choix obligatoire « Justifié » / « Non justifié » (deux grands boutons, rien de présélectionné) ; non justifié = absence ; journalisé et modifiable. | `retirer`, `modifier_justification` | `test_rg09_*` |
| RG-10 | Motif de retrait facultatif. | — | `test_rg10_*` |
| RG-11 | Toute place libérée déclenche le passage automatique. | `promouvoir` | `test_rg11_*` |

### 8.4 Pointage

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-12 | Présent / absent uniquement. | `core/services/pointage.py` | `test_rg12_*` |
| RG-13 | Présent par défaut ; l'agent passe les absents. | `lignes_a_afficher` | `test_rg13_*` |
| RG-31 | Salle déjà prise : à la création d'une séance, de séances répétées ou au changement de salle ou d'horaire, si une autre séance non annulée occupe la même salle à un moment qui chevauche, l'écran le signale (activité, jour, horaire) ; la personne choisit une autre salle ou coche « Je garde cette salle quand même ». L'accord est noté au journal à son nom (« salle_partagee ») et la page de la séance affiche « Salle partagée ». Un accord ne vaut que pour la salle, l'horaire et les dates montrés. | `salle_occupee`, `noter_salle_partagee` | `activites/tests/test_salle_occupee.py` |
| RG-32 | Suivi des e-mails (Administration → « Suivre les e-mails envoyés », droit de voir les fiches) : chaque e-mail aux participants et aux intervenants avec son état (parti, en attente avec l'essai suivant, échec définitif, plus utile), filtres par état, recherche, filtre par personne depuis la fiche ; bandeau quand des e-mails ne partent pas. Échec définitif d'un e-mail à un participant → la personne est ajoutée à « À contacter » (« E-mail non remis »), avec la cause en clair : son adresse ou la messagerie (seuls le type d'erreur et le code SMTP sont gardés, jamais le texte du serveur). « Renvoyer » (un e-mail, ou les échecs des 7 derniers jours dont la séance n'a pas commencé) et « Elle ne l'a pas reçu » (e-mail parti → « À contacter ») : droit de modifier les fiches, notés au journal ; un renvoi réussi ferme la ligne « À contacter ». Adresse affichée selon l'accès aux coordonnées ; lien personnel jamais affiché. E-mails aux collègues : un échec est affiché et noté au journal (sans le lien). | `core/services/emails.py` (`_a_prevenir`, `renvoyer`, `signaler_non_recu`, `etat_envoi`), `administration/views_emails.py` | `administration/tests/test_suivi_emails.py` |
| RG-14 | Ajout sur place (aussi pendant et après la séance) : fiche existante, avec une adhésion de l'année et une formule de l'activité, comme toute inscription (toujours vérifié ; seules ces personnes sont proposées) ; inscription pour cette séance seulement. Séance complète : possible seulement si l'agent autorise le dépassement des places, enregistré à son nom (inscription et journal). Qui : les profils qui voient les fiches, et l'animateur désigné pour l'activité (sur ses activités seulement) ; jamais l'intervenant extérieur (lien de pointage). | `ajouter_sur_place` | `test_rg14_*` |
| RG-15 | Création rapide d'une fiche (nom, prénom, formule de l'activité), désactivée par défaut, activable. | `creer_fiche_rapide` | `test_rg15_*` |
| RG-16 | Correction sans limite de durée, journalisée (avant, après, qui, quand). | `corriger`, `CorrectionPointage` | `test_rg16_*` |

Ouverture : dès l'heure de début et pour toute séance passée ; jamais pour une séance future (« Pointage le jour
même »). Ouverture simultanée sur deux appareils : simple avertissement (`test_ouverture_simultanee_*`).

### 8.5 Liste d'attente et passage automatique

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-17 | Une liste par séance, vidée une fois la séance passée (personnes conservées dans le journal). | `cloturer_seances_passees` (tâche de la nuit) | `test_rg17_*` |
| RG-18 | La première personne est inscrite, sauf conflit d'horaire, adhésion inactive ou formule non autorisée : elle est passée et la suivante prise. Quand l'obstacle disparaît (retrait, annulation ou changement d'horaire de la séance en conflit, renouvellement, réactivation, formules modifiées), le passage est retenté avant toute nouvelle inscription. | `promouvoir`, `relancer_attentes` | `test_rg18_*`, `ListeAttentePrioritaire` |
| RG-19 | E-mail à la personne, adresse générique du service en copie. | `core/services/emails.py` | `test_rg19_*` |
| RG-20 | Sans e-mail : liste « À contacter » (accueil et administration), case « Prévenu(e) ». | `AContacter`, `participants:a_contacter` | `test_rg20_*`, `AContacterEcran` |

### 8.6 Absences répétées

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-21 | Seuil (3, paramètre) d'absences injustifiées, toutes activités, sur l'année civile (paramètre) : absences au pointage + retraits tardifs non justifiés. | `core/services/absences.py` | `test_rg21_*` |
| RG-22 | Aucune action automatique ; au seuil, nouvelles inscriptions « à confirmer » (sans place ni e-mail par défaut) ; listées avec les absences répétées. | `statut_previsible`, `confirmer` | `test_rg22_*` |
| RG-23 | Liste visible de tous les agents (l'intervenant extérieur n'a pas de compte). Chacun n'y voit que les personnes et les séances des activités qu'il peut lire ; le détail d'une personne demande l'accès à sa fiche (audit du 21/12/2026, DRO-05 ; la règle doit être revue par le Service Seniors). | `Droits.peut_voir_absences` | `test_rg23_*`, `test_dro05_*` |

### 8.7 Année d'adhésion et renouvellement

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| RG-24 | Fiche active du 1er janvier au 31 décembre. | `Adhesion` (une par année) | `test_rg24_*` |
| RG-25 | À partir de mi-décembre : écran « Préparer le renouvellement » (case par personne), adhésion en cours toujours active. | `participants:renouvellement` | `test_rg25_*`, `test_renouveler_*` |
| RG-26 | Au 1er janvier : fiches non renouvelées désactivées, inscriptions futures annulées, lecture seule, rapport au journal. | `core/services/annee.py` (`bascule_annuelle`) | `test_rg26_*` |
| RG-27 | Conservation : 24 mois après la date de la séance (DUA 841/16). Chaque nuit, une séance plus ancienne ne garde que ses nombres d'inscrits, de présents et d'absents ; fiche sans inscription, présence, adhésion ni modification depuis cette durée supprimée ; adhésions, e-mails et demandes de contact plus anciens supprimés ; journal sans nom de personne. Plus de pointage sur une telle séance. Journal des actions, journal des consultations, comptes et intervenants désactivés : supprimés après leur durée, renseignée par le délégué à la protection des données (vide : rien n'est supprimé). Sessions expirées supprimées chaque nuit. | `core/services/conservation.py` (`appliquer`) | `test_rg27_*`, `test_rgp06_*` |

### 7.6 Indicateurs des statistiques

Définitions retenues, calculées par `statistiques/calculs.py` sur les séances **non annulées** de la période, limitées
aux activités que l'agent peut lire :

| Indicateur | Définition |
|---|---|
| Présences / présents | Lignes « présent » des pointages validés. |
| Absences / absents | Lignes « absent » des pointages validés (les retraits tardifs non justifiés comptent pour RG-21, pas ici). |
| Personnes différentes | Participants présents au moins une fois. |
| Taux de présence | Présents ÷ (présents + absents). |
| Taux de remplissage | Places occupées par des inscrits ÷ places proposées (somme des capacités). |
| Activité qui attire le plus de monde | Activité qui a le plus de présences. |
| Personnes en attente | Inscriptions en liste d'attente des séances à venir. |

### 11. E-mails aux participants

| Règle | Énoncé | Mise en œuvre | Tests |
|---|---|---|---|
| MAIL-01 | Confirmation d'inscription à la personne inscrite par un agent (un seul e-mail pour « Inscrire chaque semaine », séances en liste d'attente citées) et à la confirmation d'une inscription « à confirmer ». Pas d'e-mail en liste d'attente ni sans adresse (rien à « À contacter »). | `emails.confirmer_inscriptions` | `ConfirmationDInscription` |
| MAIL-02 | Rappel avant chaque séance où la personne est inscrite (48 h avant par défaut, réglable : une annulation faite après le rappel reste en général avant le délai de retrait de 24 h), une seule fois ; pas pour une séance annulée ou commencée ; refait si l'horaire change ; inutile si la confirmation ou le passage depuis la liste d'attente arrive après l'heure du rappel. | `emails.preparer_rappels` (commande `envoyer_emails`) | `RappelAvantLaSeance` |
| MAIL-03 | Lien personnel d'annulation dans ces e-mails : sans compte, la personne voit ses séances à venir et annule sa venue ou quitte une liste d'attente, après confirmation. Une annulation après le délai de retrait est « à qualifier » par un agent (section 5). Le lien fonctionne jusqu'à 30 jours (réglable par le DPO ou l'administrateur) après la dernière séance citée dans l'e-mail, puis plus jamais ; il est échangé contre une session et l'adresse affichée ne le contient pas. Seule l'empreinte du jeton est en base ; le lien est mis dans l'e-mail au moment de l'envoi. Un lien valable s'ouvre toujours, même après trop de jetons faux depuis la même adresse. Chaque annulation faite avec le lien est confirmée par e-mail (mis en file). | `core/services/annulation.py`, `core/services/lien_personnel.py`, `core/jetons.py`, `participants/annulation.py` | `AnnulationParLaPersonne`, `LimitationDesEssais`, `JetonEchangeContreUneSession`, `DureeDeValidite`, `EmailDeConfirmationDeLAnnulation`, `JetonsJamaisEnClair`, `MigrationDesLiensExistants`, `LienValableJamaisBloque` |
| MAIL-04 | Administration → « Choisir les e-mails envoyés aux participants » : chaque e-mail envoyé ou non, adresse du service en copie ou non, délai du rappel, texte ; lien d'annulation activé ou non. Un e-mail d'information désactivé (liste d'attente, séance modifiée ou annulée) ajoute la personne à « À contacter ». Réglages journalisés. | `administration/views.py` (`emails`, `email`, `email_lien`) | `EcransDesReglages`, `ReglagesDesEmailsDInformation` |
| MAIL-05 | Page d'accueil du site = connexion ; pas d'inscription seul. | `accounts.views.connexion` | `ConnexionEnAccueil` |
| MAIL-06 | E-mails créés par l'administration (« Créer un e-mail », droit « paramètres ») : nom, moment (à l'inscription — un seul e-mail pour une série, y compris le passage depuis la liste d'attente — ; de 1 à 168 heures ou de 1 à 60 jours avant le début de la séance, aux inscrits ; le même délai après la fin, aux inscrits, aux présents ou aux absents d'après le pointage, attendu au plus 7 jours), activités concernées (toutes, celles de sites choisis, activités choisies), envoi suspendu ou non, copie au service, texte avec les repères (repère inconnu refusé, pas de lien d'annulation après la séance), aperçu, suppression. Jamais deux fois pour une même personne et une même séance ; jamais pour une séance dont l'heure d'envoi précède la mise en service ; pas pour une séance annulée ou commencée (avant), ni à une fiche inactive ou sans adresse ; refait si la séance change avant son départ ; plus envoyé une fois suspendu ou supprimé ; nom lisible dans le suivi. Journalisé. | `core/services/emails_automatiques.py` (commande `envoyer_emails`), `administration/views_emails_automatiques.py` | `core/tests/test_emails_automatiques.py`, `administration/tests/test_emails_automatiques.py` |

## 3. Droits (section 9)

Module unique : `core/permissions.py` (objet `Droits` posé sur chaque requête). Le menu n'affiche que ce qui est
autorisé ; une adresse directe vers un écran interdit renvoie une page « Cet écran n'est pas accessible avec votre
profil » (code 403).

| Règle | Énoncé | Tests |
|---|---|---|
| DROIT-01 | Profil « Agent » (défaut du service) : le travail du service (séances, fiches, statistiques, activités et listes) et les comptes des collègues (sauf administrateurs, DPO et responsables ; version 1.27.0), sans les paramètres et textes des e-mails, le journal ni les données personnelles (audit du 21/12/2026) ; l'administrateur peut rendre des droits. Un compte qui a des réglages par site ou par activité ne règle que les activités, sites et lieux qu'il peut modifier. | `test_droit_01_*`, `administration/tests/test_agent_gere_les_comptes.py` |
| DROIT-02 | Administrateur : tout. | `test_droit_02_*` |
| DROIT-03 | Animateur : pointage et lecture des inscrits, sans coordonnées ni statistiques. | `test_droit_03_*` |
| DROIT-11 | Animateurs d'une activité : **tout compte actif** peut être choisi (Modifier l'activité → « Animateurs »), quel que soit son rôle. L'animateur s'affiche sur chaque séance (« Animée par … », avant l'éventuel intervenant extérieur), voit les séances et les inscrits de son activité même sans autre accès, en fait le pointage même sans le droit « pointage », peut y ajouter une personne arrivée sur place, et voit **en lecture seule** la fiche des personnes inscrites (ou en attente) à ses activités, pour l'année en cours et les suivantes — onglet « Mes inscrits », coordonnées selon ses droits ; rien sur les autres activités ni les autres fiches. Les **intervenants** sont les personnes extérieures, sans compte (migration 0020 : un intervenant « du service » qui avait un compte devient animateur). | `activites/tests/test_animateurs.py` |
| DROIT-20 | Profils préréglés (rôles) : on peut en **créer** (nom, phrase « pour qui », droits de départ repris d'un profil existant ou réglés à la main), les **renommer**, en régler les droits et les **supprimer** (Administration → « Créer, modifier ou supprimer un profil (rôle) », administrateur ou responsable). Un nouveau profil est proposé à « Ajouter un collègue ». Supprimer un profil ne retire aucun droit : les comptes qui l'avaient gardent exactement les leurs (affichés « Droits personnalisés »). Le profil « Administrateur » ne peut pas être supprimé (celui du premier compte). Création, modification et suppression sont notées au journal. | `administration/tests/test_profils.py` |
| DROIT-04 à 06 | Intervenant extérieur : pas de compte, mais un **lien de pointage** personnel envoyé par e-mail (Administration → Intervenants, droit « comptes et droits »). Il ouvre seulement les séances du jour des activités cochées, les prénoms et noms de leurs inscrits et « Présent / Absent » ; ni fiches, ni coordonnées, ni autres jours, ni correction d'un pointage validé. Refusé après la date de fin (au plus 4 mois après l'envoi, durée maximale réglée par l'administrateur), si le lien est rendu inutilisable ou renvoyé (nouveau lien à chaque envoi), si l'adresse change, si l'intervenant est désactivé ou n'est plus « extérieur ». Dernière utilisation affichée ; plus de la moitié d'absents : e-mail au service. | `test_droit_04_*` à `test_droit_06_*` (`core/tests/test_lien_pointage.py`), `LienDePointagePlafonne`, `AlerteAbsentsParLien` (`core/tests/test_liens_personnels_audit.py`) |
| DROIT-07 | Compte désactivé : aucun droit. | `test_droit_07_*` |
| DROIT-10 à 13 | Secteurs (site ou activité), niveaux aucun / lecture / modification, l'activité l'emporte sur le site. | `test_droit_10_*` à `test_droit_13_*` |
| DROIT-14, 15 | Coordonnées : aucune / celles de ses secteurs / toutes. | `test_droit_14_*`, `test_droit_15_*` |
| DROIT-16 à 18 | Pointage, écrans et fonctions d'administration réglables un par un. | `test_droit_16_*` à `test_droit_18_*` |
| DROIT-08 | Lien de pointage : ni ajout sur place ni création de fiche, aucun lien vers les fiches. | `test_droit_08_*` |
| DROIT-19 | Sans accès aux coordonnées d'une personne : ni affichées ni modifiables, même dans « Modifier la fiche ». | `test_droit_19_*` |
| DROIT-20, 21 | Accueil et fiche : aucun bouton ni lien vers une action interdite (pointage, séance d'un autre secteur, justification). | `test_droit_20_*`, `test_droit_21_*` |
| DROIT-23 | Double authentification réglable par profil : obligatoire par défaut ; facultative seulement pour un profil limité au pointage (ni fiches, ni coordonnées, « Voir seulement » sur les séances, aucune fonction d'administration ni statistiques). Vérifiée à chaque connexion et à chaque page avec les droits réels du compte (droits ajustés, exceptions par secteur en modification) : si elle devient exigée, la session est fermée et le code demandé à la connexion suivante. Connexion sans code notée au journal. Aucun autre profil ni compte ne peut s'en passer. | `accounts/tests/test_double_authentification_profil.py` |
| DROIT-22 | « Qui peut faire quoi ? » (Administration) : droits réels de chaque profil et résumé de chaque collègue, calculés par le module des droits ; un test vérifie qu'ils disent la même chose que les règles. | `core/tests/test_droits_lisibles.py` |
| DROIT-24 | « Voir comme » (Administration, droit « comptes et droits ») : aperçu **en lecture seule** de l'application avec les droits d'un collègue actif (sa fiche) ou d'un profil préréglé (« Qui peut faire quoi ? », compte type jamais enregistré, sans exception par secteur ni activité animée) ; refusé pour soi-même et pour un compte ou un profil administrateur ou responsable (comptes et journal). Bandeau sur chaque page avec « Revenir à mon compte » ; fin aussi à la déconnexion, au bout de 30 minutes, ou si la cible ou l'agent réel ne remplit plus les conditions. Aucune modification, aucun export ni téléchargement, ni hors connexion ni « Mon compte » ; coordonnées des participants seulement si la cible et l'agent réel peuvent les voir ; début, fin et toute écriture du journal au nom de l'agent réel. | `administration/tests/test_voir_comme.py` |

Les écrans sont aussi testés profil par profil (`test_*_reserve_a_qui_en_a_le_droit`, `test_on_ne_montre_que_*`).

## 4. Exigences techniques

| Domaine | Exigence | Où |
|---|---|---|
| Socle | Python 3.13, Django 5.2 LTS, PostgreSQL 16/17, gunicorn, nginx, timers systemd, Debian 13 ; aucun outil de compilation JavaScript ni service tiers. | `requirements.in`, `deploy/` |
| Dépendances | Épinglées avec empreintes, `ruff`, `pip-audit`, `coverage`. | `requirements.txt`, `requirements-dev.txt` |
| Configuration | Variables d'environnement ; production par défaut (refus sans clés) ; e-mails dans `var/mail/` en développement. | `seniors/settings.py` |
| Sécurité | HTTPS, double authentification, limitation des tentatives, en-têtes, sessions limitées, aucune donnée personnelle dans les adresses. | `docs/securite/mesures.md` |
| Hors connexion | Pointage seulement, données minimales sur l'appareil, envoi différé, écarts gardés, effacement. | `docs/architecture.md` §5 |
| Export | `.xlsx` compatible Excel 2019 et ONLYOFFICE, sans formule ni macro. | `statistiques/xlsx.py` |
| Couverture | 85 % au moins du code métier (90 % mesurés à la version 0.1.0). | `pyproject.toml` |

## 5. Fonctionnement retenu

Choix qui complètent le cahier des charges. « Réglable » : il se change dans Administration → Régler les paramètres
(ou à l'endroit indiqué), la valeur écrite ici étant celle d'origine. Les autres sont fixés dans l'application.

| Sujet | Fonctionnement | Réglage |
|---|---|---|
| Inscription « à confirmer » (RG-22) | Ne réserve pas de place et n'envoie pas d'e-mail tant qu'un agent ne l'a pas confirmée. | Réglable |
| Liste d'attente et seuil d'absences | Une place en liste d'attente prise avant d'atteindre le seuil reste valable : le passage automatique inscrit la personne. Sinon, elle passe « à confirmer ». | Réglable |
| Période de calcul des absences | Année civile (autre choix : les 12 derniers mois). | Réglable |
| Fiche désactivée | Reste en lecture seule ; pour un retour, on crée une nouvelle fiche (les homonymes sont signalés). Autre choix : un agent qui modifie les fiches peut la réactiver avec une adhésion de l'année (noté au journal). | Réglable |
| Ouverture du renouvellement (RG-25) | 15 décembre. | Réglable |
| Création rapide au pointage (RG-15) | Désactivée. Activée : nom, prénom et une formule de l'activité (adhésion de l'année créée avec), sans coordonnées ; la fiche est signalée « à compléter » au journal. | Réglable |
| Adresse générique du service | Vide : aucun e-mail n'est mis en copie. | Réglable |
| Copie au service | Copie des messages d'information (liste d'attente, séance modifiée ou annulée) ; pas de copie de la confirmation ni du rappel. Une copie ne reproduit jamais le lien personnel d'annulation. | Réglable, e-mail par e-mail (Choisir les e-mails) |
| Annulation par la personne après le délai de retrait (RG-09) | « À qualifier » par un agent (justifiée ou non), visible sur la fiche, la page « Absences répétées » et l'accueil ; elle ne compte pas comme absence avant d'être qualifiée. Autres choix : justifiée ou non justifiée d'office. | Réglable (Choisir les e-mails → lien d'annulation) |
| Durées de conservation (RG-27) | Participants : 24 mois (durée fixée par le délégué à la protection des données). Minimum de cette durée, journal des actions, journal des consultations, comptes et intervenants désactivés : sans valeur par défaut, renseignés par le délégué à la protection des données (vide : rien n'est supprimé, rappel au DPO et à l'administrateur). Une baisse est confirmée avec le nombre de données supprimées. | Réglable (droit « Données personnelles ») |
| Page « Vos données personnelles » | Texte du délégué à la protection des données ; page publique `/vos-donnees/`, en lien en bas des e-mails aux participants et de la page d'annulation. La durée de conservation des inscriptions qui y est écrite (partie « Combien de temps ? ») suit la durée réglée. | Réglable (texte), par le DPO ou l'administrateur (« Modifier le texte « Vos données personnelles » ») |
| Profil « Gestionnaire » | Séances, inscriptions et listes d'attente, fiches et coordonnées, activités et formules, statistiques ; ni comptes et droits, ni paramètres, ni journal, ni données personnelles. | Modifiable (Administration → profils) |
| Séance déjà commencée | Ne se modifie ni ne s'annule ; les absences se notent au pointage (l'écran l'explique). | Fixé (`core/services/seances.py`) |
| Changement du seul nombre de places | Aucun message aux inscrits (rien ne change pour eux) ; tout autre changement les prévient. | Fixé (`core/services/seances.py`) |
| Même pointage validé sur deux appareils | La seconde validation n'écrase rien sans le montrer : l'écran liste les personnes qui changeraient ; l'agent garde sa saisie (correction notée) ou revient. | Fixé (`accueil/views.py`) |
| Nouvelle fiche créée par un compte limité à ses secteurs | Ni téléphone, ni e-mail, ni note à la création (ce compte ne pourrait ni les voir ni les corriger ensuite) ; un compte qui voit toutes les fiches les complète. | Fixé (`core/permissions.py`) |
| Contenu de la fiche | Nom, prénom, e-mail, téléphone, note ; tout autre champ passe d'abord par le délégué à la protection des données. | Fixé (`core/models/participants.py`) |
| Copie remise à une personne (droit d'accès) | Page à imprimer (ou à enregistrer en PDF), en français simple, complète : fiche, adhésions, inscriptions, présences, e-mails reçus, demandes de contact, demandes sur ses données, historique ; sans lien personnel. Fichier JSON pour un autre logiciel, sans lien personnel, réservé au service. | Fixé (`core/services/copie_donnees.py`) |
| Statistiques | Définitions de la section 7.6 ; tous les sites ensemble ou chacun séparément. | Fixé (`statistiques/calculs.py`) |
