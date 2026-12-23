# Journal des versions

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Numérotation : `VERSION`.

## [Non publié]

## [1.27.1] — 2026-12-23

**Les agents créent les comptes de leurs collègues, sans passer par la DSI.** **Migration** `core 0048` (un droit ajouté ;
l'ancienne version fonctionne avec). La 1.27.0, préparée le même jour, n'a pas été mise en service : ne pas l'installer.

- **Profil « Agent »** : il crée, règle et désactive les comptes des autres agents, des gestionnaires et des animateurs, et
  envoie les liens de pointage des intervenants. Il ne règle ni son propre compte, ni un compte administrateur, DPO ou
  responsable, et ne donne jamais un droit qu'il n'a pas. Paramètres, textes des e-mails et journal ne changent pas.
- **Comptes en place** : la mise à jour ajoute ce droit aux comptes « Agent » et le note au journal ; un compte dont
  l'administrateur a changé les droits reste tel quel.
- **Profil « Responsable »** (comptes et journal) : toujours donné par l'administrateur seul.
- **Profils préréglés**, communs à tout le service : créés, modifiés ou supprimés par l'administrateur ou un responsable ;
  un agent voit le tableau « Qui peut faire quoi ? ».
- **« Voir comme »** : reste proposé pour le profil et les comptes « Agent ».
- **Comptes de l'annuaire et de Microsoft** : chacun n'est rattaché qu'à un seul compte de l'application.
- **Fiche d'un collègue** : appareils connectés et adresses IP affichés à qui peut régler ce compte.
- **Activité citée dans les droits d'un collègue** : elle s'archive, elle ne se supprime plus.
- **Guides et documents Word** mis à jour (dossier de projet en version 1.3, fiche de sauvegarde en 1.4).

## [1.26.2] — 2026-12-22

**Ajustements de la 1.26.1 : mise à jour, retour en arrière, tablette partagée, connexions.** **Aucune migration.**

- **Fin de la mise à jour** : quand l'entrée du serveur (site nginx) vient d'une version plus ancienne, le script propose de
  la régler tout de suite (`deploy/regler-ouverture.sh`, Entrée garde les réponses) ; sans clavier, le bilan donne la
  commande à lancer.
- **Retour en arrière avec la base** : seules comptent les fiches anonymisées depuis la mise à jour ; la commande qui supprime
  la base quittée est affichée à la fin.
- **Tablette partagée** : sans réseau, la page de pointage reste utilisable jusqu'à la date limite et garde les choix en
  cours après un rechargement ; « Quitter » n'attend plus qu'un court instant un réseau qui ne répond pas ;
  un seul agent à la fois par tablette, même avec plusieurs onglets.
- **Connexions** : seuls les envois du formulaire comptent dans la limite de nginx, relevée pour les équipes qui sortent par
  une même adresse ; rappel à l'administrateur quand le réseau de la collectivité est à indiquer (Administration,
  « Sécurité des connexions »).
- **Activités, sites, lieux et intervenants** : écrans adaptés aux réglages par site ou par activité.
- **Adresses de sites dans les textes** : plus de formes reconnues (`core/terminaisons.txt`) ; les adresses e-mail restent permises.
- **Supervision** : l'état du serveur est récrit après la sauvegarde de la nuit.
- **Dossier de projet en Word mis à jour** (`docs/projet/`, remis dans `documentation/` du kit) : les six documents
  décrivent la version 1.26.2 ; ils passent en version 1.2, la fiche de sauvegarde en 1.3.
- **Procédure Word complétée** : questions de la fin de la mise à jour, liaison avec le relais, date de fin de la liaison
  sans chiffrement avec l'annuaire, et étape A8 « Revenir à la version d'avant ».

## [1.26.1] — 2026-12-22

**Tablette partagée : pointage sans réseau fiable après « Quitter »** ; **adresse des alertes demandée par les
scripts**. **Aucune migration.**

- **Adresse prévenue des pannes et des alertes de sécurité** : une seule question, à l'installation
  (`deploy/assistant.sh`), dans `deploy/regler-messagerie.sh` et une seule fois à la mise à jour, si aucune adresse n'est
  réglée. L'adresse proposée vient du modèle de réponses (`ALERTES_EMAIL`), jamais du code de l'application ; `aucun` =
  pas d'adresse ; sans clavier ou avec `--oui`, rien n'est demandé. Nouvelle commande `seniors-manage regler_alertes`,
  qui garde une adresse de sécurité réglée à part.
- **Réponses proposées entre crochets** dans l'installation et les réglages, comme pour Rendevo : Entrée garde la valeur,
  `aucun` l'efface. Avant, elle était déjà écrite sur la ligne : la réponse tapée en suivant la procédure s'y ajoutait
  (port « 587587 », « Service SeniorsService Seniors »).
- **Page hors connexion gardée avec ses fichiers** : « Quitter » vide la réserve de fichiers de la tablette ; après une
  reconnexion, la page hors connexion y revenait sans ses styles ni ses scripts. Sans réseau, elle pouvait rester sur
  « Chargement des séances… » et empêcher de pointer. Les fichiers manquants sont désormais remis avant la page,
  ou au rafraîchissement suivant si le réseau est trop faible (`core/static/core/sw.js`).
- **Pointage enregistré jamais reproposé** : au retour du réseau, des données du jour calculées avant l'envoi mais
  reçues après lui remontraient « Faire le pointage » pour la séance ; la
  séance en est maintenant retirée et les données sont demandées de nouveau.
- **Essai navigateur de la tablette** : il attend la fin de la mise à jour lancée par la page rechargée (cause de ses
  échecs irréguliers), vérifie que les fichiers de la page hors connexion sont gardés, et utilise
  l'heure de Paris avec des séances bornées à la journée. Il attend aussi que chaque envoi bloqué
  soit arrêté avant de changer de page (un envoi parti à cet instant échappait au blocage).

## [1.26.0] — 2026-12-21

**Cohérence et finition des écrans** (audit du 21 décembre 2026, constats DES-04 à DES-11 et UTI-04). **Aucune migration.**

- **Un seul sens pour « Annuler » (DES-04)** : le bouton de sortie des formulaires devient « Ne pas enregistrer ». Une
  fiche déjà renouvelée affiche « Déjà renouvelée pour 2027 (Formule …) » et propose « Modifier les formules ».
- **Listes de personnes par pages (DES-05)** : renouvellement, données personnelles, inscription et ajout sur place
  s'affichent par pages de 50, avec une recherche faite par le serveur à partir de 2 lettres (`core/recherche.py`),
  toujours après le filtre de droits. Renouvellement : filtre « Pas encore renouvelées », « Cocher tout le monde sur
  cette page » et cocher les fiches de toutes les pages, avec un récapitulatif chiffré (refusé si le chiffre a changé).
  La recherche reste possible dans l'aperçu « Voir comme ».
- **Noms et dates (DES-06)** : « NOM Prénom » dans les listes triées par nom, « Prénom Nom » dans les phrases, une seule
  date courte (« mar. 22 déc. ») ; règle écrite dans `docs/developpement.md`.
- **Boutons (DES-07)** : une seule couleur pour enregistrer ou valider, une seule classe rouge pour ce qui supprime.
- **Tailles de texte (DES-08)** : sept tailles, rien sous 16 px.
- **Pointage (DES-09)** : sélecteurs à deux positions qui montrent l'état choisi (tri, affichage des noms).
- **Tablette (DES-10)** : le prénom de l'agent connecté s'affiche à côté des initiales.
- **Séance (DES-11)** : toute la ligne d'un inscrit mène à sa fiche ; « Retirer » reste un bouton à part.
- **Retours d'information (UTI-04)** : « X est retiré(e). Sa place est donnée à Y (prévenu(e) par e-mail / à appeler). » ;
  encart liste d'attente aussi pour une inscription à confirmer sur une séance complète.

## [1.25.0] — 2026-12-21

**Restauration, plan de reprise et documentation d'exploitation** (audit du 21 décembre 2026, constats EXP-04 à
EXP-08, contrôles de Rendevo du chantier des sauvegardes). **Aucune migration.**

- **Restauration sans risque pour la base en service (EXP-04)** : `scripts/restore.sh` vérifie d'abord l'empreinte
  SHA-256 de la copie (copie sans empreinte refusée, sauf `--sans-empreinte`) ; si la copie de précaution de l'état
  actuel échoue, rien n'est changé et l'application repart (sauf `--sans-copie-prealable`). La copie est restaurée
  dans une base temporaire, avec le compte de l'application (jamais « postgres »), en une seule transaction, arrêt à
  la première erreur ; la base en service n'est remplacée (échange des noms, en une transaction) que si tout a
  réussi, et elle est gardée sous le nom `seniors_avant_restauration_<date>`. Si les migrations ou la réapplication
  des effacements échouent, ou si la restauration est interrompue (Ctrl-C, fenêtre fermée), l'état d'avant revient ;
  si ce retour est impossible, l'application reste arrêtée et désactivée. Copies de la nuit suspendues pendant la
  restauration. `restore.sh --nettoyer` liste et supprime les bases gardées ; le contrôle de la nuit les signale
  au-delà de 7 jours ; la désinstallation les supprime aussi.
- **Clé du serveur contrôlée** : nouvelle commande `seniors-manage verifier_cle`, lancée par la restauration et par
  le retour arrière avec la base : avertit si `SENIORS_TOTP_KEY` ne lit pas les secrets de double authentification
  restaurés.
- **Base fermée aux autres rôles** (`REVOKE CONNECT … FROM PUBLIC`) à l'installation, à la mise à jour et pour les
  bases créées par la restauration.
- **Plan de reprise (EXP-05)** : procédure d'exploitation, partie F : essai de restauration sur la machine de recette
  avant l'ouverture puis tous les 6 mois, avec la fiche où la DSI note date, durée mesurée et résultat (F4) ; plan de
  reprise dont la durée et la perte acceptées sont fixées par la DSI et le Service Seniors (F5). Aucun essai n'est
  déclaré fait. Tous les chemins de restauration refont les effacements demandés par les personnes.
- **Documentation d'exploitation (EXP-06)** : la procédure d'exploitation est le document de référence, les autres y
  renvoient ; passages périmés retirés (« une seule commande fait tout », essai annuel) ; statut « À valider » tant que
  des champs manquent ; `core/tests/test_kit.py` vérifie l'expéditeur, la fréquence des copies et les migrations de
  chaque version, dont la liste des versions qui ne changent pas la base.
- **Compte de service de l'annuaire (EXP-07)** : la procédure Word ne cite plus le compte d'une personne : compte de
  service dédié, en lecture seule, créé par la DSI ; expéditeur `rendevo1@` comme partout ailleurs.
- **Journaux techniques (EXP-08)** : journaux du site dans `/var/log/nginx/seniors/` (déplacés à la mise à jour avec
  leurs anciennes rotations), un fichier par jour, compressés (`/etc/logrotate.d/seniors`) ; durée fixée par le RSSI
  et le DPO, réglable sur le serveur (`./deploy/regler-systeme.sh --journaux-jours`, `--journal-taille`), appliquée
  aussi au journal du système ; sans durée fixée, règles de Debian et de systemd. Envoi au serveur de journaux de la
  DSI documenté (étape F6).
- Fiche sauvegarde et restauration et DAT (section 4.3) mis à jour, à la charte de la DSI.

## [1.24.1] — 2026-12-21

**Tests et organisation du code** (audit du 21 décembre 2026, constats COD-04, COD-05, COD-06, COD-07 et MET-11).
**Aucune migration de la base.** Rien ne change à l'écran pour les agents.

- **Cause des pannes de connexion notée (COD-07)** : quand l'annuaire ou le compte Microsoft ne répond pas, le journal
  du serveur reçoit une ligne « seniors.auth » (serveur, opération, classe et message de l'erreur), sans mot de passe,
  secret, code ni jeton (masqués). À lire avec `journalctl -u seniors --since today | grep seniors.auth` (procédure,
  étape E5). Socle commun : à reporter dans Rendevo.
- **Code cryptographique mieux vérifié (COD-04)** : un test pour chaque refus de la vérification du jeton Microsoft et
  du document de découverte (`accounts/tests/test_oidc_refus.py`, 99 % du fichier couvert), 518 signatures RSA de
  référence du projet Wycheproof (licence Apache 2.0, `THIRD-PARTY-NOTICES.md` §7.7), valeurs connues du chiffrement
  du secret de double authentification (`core/tests/test_chiffrement.py`). L'option d'une bibliothèque reconnue
  (cryptography, PyJWT, joserfc) est décrite, non retenue : `docs/securite/cryptographie.md`. Socle commun : à
  reporter dans Rendevo.
- **Tests de bout en bout dans l'intégration continue (COD-05)** : nouveau travail « e2e » (Chromium, Playwright,
  axe-core à versions fixées dans `e2e/package-lock.json`) : tablette partagée, accessibilité de 15 pages, menu sur
  tablette, écran « Session terminée », pointage hors connexion. Les tests préparent eux-mêmes données et sessions :
  `manage.py preparer_e2e`, par une vraie connexion (mot de passe, puis code) ; il refuse tout sauf une base locale
  dédiée `seniors_e2e` en développement, et remplace `e2e/session_demo.py`. Le test des alertes ne dépend plus de
  systemd (il échouait dans l'intégration continue).
- **Règles de gestion sorties des vues (COD-06)**, chacune avec son journal dans la même transaction :
  changement de mot de passe, renvoi du lien d'accès, renouvellement du lien personnel, création, réglage et
  suppression d'un e-mail créé par l'administration, ligne « À contacter » marquée prévenue (plus deux fois en même
  temps). Les e-mails aux agents, les jetons des liens et l'activation de la double authentification passent dans
  `core` (`core/services/emails_agents.py`, `core/jetons.py`, `core/services/activation.py`) : `core` ne dépend plus
  de l'application `accounts` (test `core/tests/test_dependances.py`). Les liens déjà envoyés restent valables.
- **Concurrence réelle et essai de charge (MET-11)** : dernière place demandée par deux personnes, même personne
  inscrite deux fois, même envoi hors connexion reçu deux fois en même temps (deux connexions à PostgreSQL) ;
  `loadtest/charge.py` reprend les mesures de l'audit (3 000 personnes, 59 000 inscriptions), sur un poste de
  développement seulement.

## [1.24.0] — 2026-12-21

**Fiabilité du pointage hors connexion, de la messagerie et des pages lourdes** (audit du 21 décembre 2026, constats
MET-02, MET-03, MET-04 et DES-01). **Une migration de la base** (`core 0047` : un état ajouté aux pointages envoyés
par les tablettes) ; l'ancienne version fonctionne avec.

- **Pointage hors connexion refusé gardé** (MET-02) : la tablette ne retire de sa file que les pointages enregistrés,
  identiques, en écart, ou déjà réglés sur le serveur. Un pointage refusé reste, dans un bandeau rouge qui donne la
  cause (séance annulée, pas encore commencée, droits, séance qui n'existe plus, durée de conservation, date limite
  dépassée), avec « Réessayer » (le serveur traite de nouveau le même envoi) et « Abandonner » (le pointage d'une
  collègue n'est abandonnable que si le serveur en garde une copie). Le serveur garde les refus qu'il a reçus :
  « Écarts hors connexion » les liste avec les présences reçues (seules les personnes de la séance sont nommées),
  « Appliquer au pointage » (pointage enregistré, ou corrigé avec chaque changement tracé) et « Laisser de côté »,
  pour un agent qui peut pointer la séance ; notés au journal. « Je veux… » les compte avec les écarts.
- **Accueil à jour après un envoi** (DES-01) : après un pointage hors connexion enregistré, l'Accueil est rechargé
  (« Pointage fait », « Voir le pointage ») et le message de réussite s'y affiche ; jamais pendant « Quitter ».
- **E-mails quand la messagerie ne répond plus** (MET-03) : une seule connexion au serveur de messagerie par passe ;
  dès qu'il ne répond pas (ou refuse les réglages), la passe s'arrête et les e-mails dus comptent cet échec sans
  nouvel essai (même calendrier d'essais, même abandon et même alerte de panne qu'avant, au lieu d'attendre le
  serveur e-mail par e-mail) ; une adresse refusée n'arrête pas la passe ; une reconnexion si le relais coupe la
  connexion après plusieurs e-mails. Les e-mails d'information (séance annulée ou modifiée, place obtenue depuis la
  liste d'attente, lien de pointage, alerte des absents, e-mails aux collègues) partent avant les confirmations, puis
  les rappels. Une passe s'arrête d'elle-même après 10 minutes.
- **Participants : seules les fiches montrées sont envoyées** (MET-04) : liste par pages de 50 ; recherche faite par
  le serveur à partir de 2 lettres, sans tenir compte des accents, 50 résultats au plus, dans le même périmètre que la
  liste (l'animateur : ses inscrits) ; le texte cherché ne passe jamais dans l'adresse (en-tête de la requête, ou
  formulaire sans JavaScript) ; le journal des consultations note le nombre de fiches montrées. Une fiche s'ouvre
  sans la liste (le champ de recherche reste). « Préparer le renouvellement » s'affiche par pages de 50, avec une
  recherche ; l'enregistrement ne concerne que les fiches affichées.
- Guides de l'agent et de l'administrateur ; scénario `e2e/hors_connexion.js` complété (Accueil après envoi,
  pointage refusé puis abandonné).

## [1.23.0] — 2026-12-21

**Accessibilité des formulaires, du clavier et des messages** (audit du 21 décembre 2026, constats ACC-03 à ACC-08).
Aucune migration.

- **Erreurs des formulaires** (ACC-03) : aide et erreur de chaque champ reliées au champ (`aria-describedby`, y
  compris pour les groupes de cases) ; en cas d'erreur, résumé en haut du formulaire (`role="alert"`, focus dessus au
  chargement) avec un lien vers chaque champ, et titre de la page qui commence par « Erreur : ». Résumé ajouté aux
  formulaires qui n'en avaient pas (connexion, code, mots de passe, inscription, annulation de séance,
  renouvellement, journal, consultations…).
- **Clavier** (ACC-04) : lien « Aller au contenu » visible quand il reçoit le focus ; sur le pointage, un bouton
  qui reçoit le focus ne passe plus sous la barre « Valider le pointage » ; sur un écran peu haut (500 px au plus),
  l'en-tête et la barre ne restent plus collés.
- **Messages** (ACC-05) : zone vide au chargement puis messages remis peu après, pour être annoncés par les lecteurs
  d'écran ; erreurs et avertissements gardés jusqu'à leur fermeture ; bouton « Fermer » sur chaque message ; les
  autres messages restent tant que le pointeur ou le focus est dessus. Sur le pointage, ils s'affichent en haut.
- **Pointage hors connexion** (ACC-06) : boutons Présent/Absent groupés et nommés par la personne, comme sur l'écran
  en ligne, pictogrammes cachés aux lecteurs d'écran ; focus remis sur le titre après chaque nouvel affichage.
  Contrôlé par `e2e/hors_connexion.js`.
- **Contrastes** (ACC-07) : contour des champs et des boutons Présent/Absent à 3,7:1 sur blanc, cases de choix
  bordées plus foncé ; mentions « Pointage à 14h00 », « Séance annulée »… lisibles (plus de transparence).
- **Avant la déconnexion pour inactivité** (ACC-08) : la page reçoit du serveur le temps qui reste (inactivité ou
  durée maximale, la plus proche). Deux minutes avant, ce temps est relu sans rien prolonger (adresse
  `/session/maintien/`, requête marquée automatique) ; s'il est toujours court, une fenêtre « Votre session va se
  fermer » propose « Rester connecté », qui envoie une requête ordinaire : le serveur la compte comme une activité.
  La durée de déconnexion et la durée maximale d'une session (10 heures) ne changent pas. Contrôlé par
  `e2e/fin_de_session.js`.

## [1.22.2] — 2026-12-21

**Connexion par l'annuaire : trois écarts corrigés** (suite de COD-02 et AUT-02, `docs/securite/socle-commun-rendevo.md`).
Aucune migration.

- **Mot de passe vide, fait seulement d'espaces ou contenant le caractère nul** : refusé dès le début, avant toute
  lecture du compte et tout essai réservé, avec le même message que tout autre refus.
- **Règle de verrouillage de l'annuaire abaissée** alors que la période compte déjà autant d'essais que la nouvelle
  limite : la suspension est posée sans envoyer un mot de passe de plus.
- **« Débloquer » pendant une vérification interrompue avant l'envoi** : un seul essai rendu, jamais deux.
  « Débloquer » rend aussi un essai quand la limite est atteinte sans suspension encore posée. Textes du journal
  (« Compte débloqué (suspension levée ; annuaire : un seul essai rendu) ») et de la confirmation corrigés.

## [1.22.1] — 2026-12-21

**Aide aux débutants** (audit du 21 décembre 2026, constats UTI-05 à UTI-08). **Aucune migration.** La logique de
sécurité de la connexion (frein global, appareil reconnu, message de refus unique) n'est pas touchée : seuls des
textes et des champs changent.

- **Connexion (UTI-05)** : le code de sécurité s'ouvre au pavé numérique, avec un lien « Utiliser un code de secours »
  qui ouvre le clavier complet ; bouton « Afficher / Masquer » sur les champs de mot de passe (`aria-pressed`, nom
  accessible) ; lien « Revenir à la connexion » sur la page d'activation ; la durée du blocage est dite en général
  (« jusqu'à une heure ; en cas de doute, appelez l'administrateur »), sans heure exacte, dans le même message pour tous.
- **Fiche d'une personne (UTI-06)** : téléphone contrôlé (10 chiffres, ou format international) avec un message clair ;
  l'avertissement de doublon donne le nom, la formule et un lien « Ouvrir cette fiche » seulement si l'agent peut voir
  cette fiche.
- **Démonstration (UTI-07)** : les deux collègues sont animateurs de leur activité, plus intervenants extérieurs ; la
  liste des intervenants n'écrit « Intervenant extérieur » que si c'est vrai.
- **Mots expliqués (UTI-08)** : phrases d'explication sous les termes de spécialiste (droits, participants,
  statistiques), « secteur » devient « site ou activité », « Université du Temps de Vivre » en toutes lettres, petit
  glossaire dans l'aide.

## [1.22.0] — 2026-12-21

**Liens personnels : durée, stockage, blocages** (audit du 21 décembre 2026, constats PUB-04 à PUB-07). **Une
migration de la base** (`core 0046`) : les jetons des liens personnels gardés en clair sont remplacés par leur
empreinte, sans casser les liens déjà envoyés ; les anciennes colonnes, vidées, restent dans la base, et l'ancienne
version fonctionne avec (les liens envoyés depuis la mise à jour ne s'y ouvrent pas ; les suivants, si).

- **Plus aucun lien personnel en clair dans la base** (PUB-05). Comme Rendevo : le jeton (256 bits) est fabriqué par
  HMAC avec une clé du serveur (`SENIORS_TOTP_KEY`, hors de la base) et un sel propre au lien ; la base ne garde que
  le sel et l'empreinte SHA-256 (`core/jetons.py`). Le texte gardé des e-mails porte le repère « [lien personnel,
  masqué] » ; le lien y est mis au moment de l'envoi, seulement s'il est toujours celui de la fiche (sinon une phrase
  dit qu'il a été remplacé). Un lien encore en clair dans un e-mail préparé avant la mise à jour est masqué dès qu'il
  est parti. L'export des données d'une personne masque les liens des e-mails. Si la clé du serveur venait à changer,
  un nouveau lien partirait avec l'e-mail suivant (jamais un lien qui ne fonctionne pas). Le lien n'est jamais mis
  dans l'objet d'un e-mail (repère `{annulation}` refusé dans l'objet).
- **Liens déjà envoyés** : le lien d'annulation reçu avant la mise à jour fonctionne jusqu'à la fin de sa validité
  (30 jours après la dernière séance citée), sans être prolongé ; les e-mails encore en file portent le nouveau lien.
  Seul un lien déjà parti dans un e-mail est gardé. « Rendre inutilisable », l'anonymisation et un changement de
  durée par le DPO valent aussi pour lui. Le lien de pointage déjà envoyé fonctionne jusqu'à sa date de fin plafonnée
  (ci-dessous) ou jusqu'au prochain envoi. Après un retour arrière du code seul, la conversion est refaite à la mise à
  jour suivante (après chaque `migrate`) : un lien rendu inutilisable pendant le retour arrière le reste.
- **Lien de pointage des intervenants extérieurs** (PUB-04) : date de fin **au plus 4 mois après l'envoi** (durée
  maximale réglée par l'administrateur seulement, dans « Régler les paramètres », de 1 à 12 mois ; elle vaut aussi
  pour les liens déjà envoyés) ; deux mois proposés. **Chaque envoi crée un nouveau lien** : celui envoyé avant ne
  fonctionne plus, et son e-mail encore en file ne part plus. La **dernière utilisation** du lien (ouverture d'une
  séance) est notée et affichée (fiche et liste des intervenants). Un pointage fait avec le lien qui compte **plus de la moitié
  d'absents** est signalé par e-mail, par la file d'envoi, à l'adresse du service (sans nom de participant), et noté
  au journal. Après la mise à jour, un lien envoyé il y a plus de 4 mois ne fonctionne plus : le renvoyer.
- **Trop d'essais** (PUB-06) : le jeton est cherché d'abord ; un lien valable s'ouvre toujours, même depuis une
  adresse IP qui a essayé trop de jetons faux (réseau de la mairie, box partagée) ; seuls les jetons faux sont
  refusés, comptés par adresse IPv4 et par réseau /64 en IPv6. La limite de nginx reste. Table des essais indexée sur
  (adresse, objet, date), au plus 100 lignes par adresse et par objet ; pour les liens, au plus 5 000 lignes en tout,
  gardées 15 minutes.
- **Version cachée sans compte** (PUB-07) : le numéro de version n'est affiché qu'à un agent connecté ; la page de
  connexion, les pages des liens personnels, les pages d'erreur et `/sw.js` ne le donnent plus (le cache du mode
  hors connexion porte une empreinte).
- La copie des données remise à la personne et le fichier pour un autre logiciel (version 1.16.0) remplacent aussi le
  repère du lien par « [lien personnel retiré de cette copie] ».
- Mesures de sécurité, configuration (`SENIORS_TOTP_KEY` sert aussi aux liens), architecture, exigences, guide de
  l'administrateur, fiche de l'intervenant extérieur ; procédures et procédure d'exploitation (Word) : version 1.22.0.

## [1.21.0] — 2026-12-21

**Tablettes partagées et pointage hors connexion** (audit du 21 décembre 2026, constats DRO-07, DRO-08, DRO-09 et
MET-01). « Quitter » touché sans réseau vidait la tablette mais laissait la session ouverte ; sans réseau, la tablette
restait au nom du dernier agent sans limite de temps ; la déconnexion d'un agent effaçait sans prévenir les pointages
d'une collègue en attente d'envoi. **Une migration de la base** (`core 0045` : un réglage ajouté, avec sa valeur en
base) ; l'ancienne version fonctionne avec.

- **« Quitter » d'abord envoyé au serveur** (DRO-07) : la tablette n'efface les séances du jour et les noms des
  inscrits qu'après la réponse du serveur. Sans réseau, les noms sont effacés tout de suite, la tablette affiche « Pas
  de réseau : la déconnexion n'est pas encore faite. Verrouillez la tablette » et renvoie d'elle-même la déconnexion
  au retour du réseau (les pointages en attente partent d'abord).
- **Date limite signée du pointage sans réseau** (DRO-08) : avec les données du jour, le serveur donne une date limite
  signée, liée à l'agent, au jour, à la session et à la tablette : la fin de la dernière séance du jour plus une
  marge (2 heures, réglable de 0 à 10 heures dans « Régler les paramètres »), jamais plus de 10 heures après la
  connexion ; chaque séance a aussi la sienne (sa fin plus la marge). Passé cette date, la page hors connexion efface
  les noms et refuse de pointer. Un pointage fait sur la tablette après la limite, reçu dans une autre session, n'est
  pas enregistré : il est gardé tel quel et noté au journal (« fait après la fin de la session »).
- **Journal** : chaque pointage arrivé d'une tablette est noté avec l'adresse IP et un identifiant de la tablette
  (tiré au hasard par la tablette, sans donnée de personne).
- **Pointages d'une collègue jamais effacés** (DRO-09, MET-01) : la file d'envoi reste sur la tablette à la
  déconnexion ; avant « Quitter », toute la file est comptée et les agents concernés sont nommés. À la connexion
  suivante, un bandeau prévient (« 2 pointages de Claire Fabre attendent sur cette tablette… ») ; l'agent connecté peut
  les envoyer à son nom (« Les envoyer à mon nom »), seulement pour les séances qu'il a le droit de pointer et avec le
  jeton de la collègue donné à cette même tablette ; le journal garde le nom de la collègue. Un identifiant d'envoi
  repris par un autre agent est refusé (la tablette en choisit un autre).
- Guides de l'agent et de l'administrateur (aide en ligne) ; scénario de bout en bout `e2e/tablette_partagee.js`.

## [1.20.0] — 2026-12-21

**Connexion par l'annuaire protégée comme celle du conservatoire** (contrôles de Rendevo laissés par le chantier 2,
`docs/securite/socle-commun-rendevo.md`). **Migration `core 0044`** : deux colonnes aux comptes, deux réglages ;
l'ancienne version fonctionne avec.

- **Mot de passe de l'annuaire : compteur propre au compte** (les codes faux n'y comptent plus). L'échec est compté
  avant l'envoi, sous un bail de 60 secondes : un seul essai à la fois par compte. Un sort inconnu après l'envoi
  (coupure, délai) compte comme un échec ; une erreur certainement antérieure à l'envoi est rendue. Au N-ième, la
  suspension est posée d'avance, sur tous les appareils ; le compteur repart de zéro à chaque suspension.
- **Règle de verrouillage de l'annuaire réglée par l'administrateur** dans « Régler les paramètres » → « Sécurité des
  connexions » (seuil et durée donnés par la DSI) : N = 2 de moins que le seuil, 3 au plus, et une suspension d'au
  moins 30 minutes, 5 de plus que celle de l'annuaire. Seuil de 1 ou 2 refusé. Tant qu'elle manque : 3 essais,
  30 minutes, et un rappel sur l'accueil de l'administration.
- **Pas de second envoi au serveur de secours** après une coupure pendant la vérification du mot de passe.
- **« Débloquer »** lève la suspension de l'annuaire en ne rendant qu'un essai, sans toucher un échange en cours ; la
  fiche du collègue montre aussi cette suspension.
- **Mot de passe fait seulement d'espaces, ou contenant le caractère nul**, refusé avant tout échange avec l'annuaire.
- **Compte Microsoft : 80 départs et retours en un quart d'heure par adresse IP** (réseau /64 en IPv6), le réseau de
  la collectivité excepté ; au-delà, « Trop d’essais depuis cet appareil ».
- Tout refus de la page de connexion garde le même message et le même travail (AUT-05) ; sur une tablette reconnue,
  les échecs de l'annuaire comptent pour la tablette. Essais réels sur un annuaire local de test (slapd) en LDAPS,
  StartTLS et sans chiffrement.

## [1.19.0] — 2026-12-21

**Données personnelles : effacement complet, conservation réglée par le DPO, journal des consultations, restauration
sans retour des personnes anonymisées** (audit du 21 décembre 2026, constats RGP-05, RGP-06, RGP-07, RGP-08, RGP-12 et
UTI-02). **Deux migrations de la base** (`core 0042` : réglages, dates de désactivation, nom du compte visé dans le
journal, table du journal des consultations, nom des intervenants retiré des anciennes lignes du journal ; `core 0043` :
liens de cette table « ON DELETE SET NULL » en base) ; l'ancienne version fonctionne avec. Aucune durée n'est fixée par
l'application : les nouvelles durées sont renseignées par le DPO.

- **Anonymisation complète** (RGP-05) : en plus de l'identité, les adhésions et les inscriptions « chaque semaine »
  sont supprimées, les e-mails automatiques déjà traités aussi ; les heures exactes (création de la fiche,
  inscriptions, confirmations, retraits, rappels, corrections du pointage) ne gardent que la date ; les lignes du
  journal des actions et du journal des consultations ne désignent plus la personne (seules les lignes « Identité
  vérifiée » et « Fiche anonymisée » restent reliées à la fiche anonyme). L'écran de confirmation dit exactement ce
  qui est effacé et ce qui reste, et rappelle de supprimer les copies des e-mails dans la boîte de l'adresse du
  service.
- **Durées de conservation renseignées par le DPO** (RGP-06, RGP-07, UTI-02) : nouvel écran « Régler la conservation
  des données », réservé au droit « Données personnelles » (DPO et administrateur) ; les durées ne sont plus dans
  « Régler les paramètres ». Nouvelles durées, sans valeur par défaut : journal des consultations, comptes des
  collègues désactivés, intervenants désactivés, minimum de la durée des participants (garde-fou), en plus du journal
  des actions. Vide : rien n'est supprimé, et un rappel s'affiche en haut de « Je veux… » pour le DPO et
  l'administrateur seulement. Une baisse (ou une première durée qui supprime quelque chose) n'est enregistrée qu'après
  une confirmation chiffrée (« N séance(s) perdront les noms cette nuit… C'est définitif »), redemandée si une durée
  change entre-temps ; le minimum ne peut pas être retiré dans le même enregistrement que la baisse.
- **Purge de nuit** : comptes désactivés depuis la durée réglée supprimés (leur nom reste dans le journal, aussi comme
  compte visé) ; intervenants désactivés supprimés s'ils n'ont plus de séance à venir ni d'activité active dont ils
  sont l'intervenant par défaut ; journal des consultations purgé ; sessions expirées supprimées (`clearsessions`).
  Les dates de désactivation des comptes et des intervenants sont notées ; ceux déjà désactivés comptent à partir de
  la mise à jour.
- **Nom des intervenants extérieurs retiré du journal** : lien de pointage envoyé ou rendu inutilisable, fiche créée
  ou modifiée, pointage fait avec le lien, changement d'intervenant d'une séance. L'intervenant est désigné par son
  identifiant ; son nom s'affiche à la lecture du journal tant qu'il existe. Les anciennes lignes sont nettoyées par
  la migration.
- **Page « Vos données personnelles »** : dans la partie « Combien de temps ? », la durée de conservation des
  inscriptions écrite en chiffres suit d'elle-même la durée réglée.
- **Journal des consultations** (RGP-08, repris de Rendevo) : chaque ouverture d'une fiche, de son formulaire de
  modification, de la liste des participants, des absences d'une personne, de la préparation du renouvellement, des
  personnes à contacter, des écrans « Données personnelles » et chaque export ajoute une ligne (agent, heure, écran,
  fiche ou nombre de fiches), sans la donnée elle-même ; noté au nom de l'agent réel pendant « Voir comme ». Écran
  « Voir qui a consulté les fiches » (filtres par dates et par agent, et « Voir qui a consulté cette fiche » depuis
  l'écran « Données personnelles » d'une personne). Le profil DPO lit ce journal et la catégorie « Données
  personnelles » du journal des actions (et elle seule).
- **Restauration** (RGP-12) : l'identifiant de chaque fiche anonymisée à la demande de la personne est noté hors de
  la base, dans `/var/lib/seniors-effacements/effacements.txt` (dossier d'état propre des services, au compte
  `seniors`), après l'enregistrement en base, et complété chaque nuit. `scripts/restore.sh` lance
  `reappliquer_effacements` avant de redémarrer l'application (échec : l'application reste arrêtée) ;
  `deploy/rollback.sh --restaurer-base` fait de même avec la version remise en service, et refuse d'avance, sans
  rien changer, un retour avec la base vers une version qui ne sait pas le faire. La liste est copiée par chaque
  sauvegarde (`/var/backups/seniors/effacements.txt`) et dans la copie chiffrée hors du serveur. Le mécanisme
  (`core/services/effacements.py`, commande `reappliquer_effacements`) sert à toute restauration.
- Guides de l'administrateur et du DPO, sauvegarde et restauration, supervision, mesures de sécurité, exigences,
  architecture ; procédures et procédure d'exploitation (Word) : version 1.19.0.

## [1.18.1] — 2026-12-21

**Copies de sécurité sans les sessions ouvertes, empreinte de chaque copie** (contrôles de Rendevo,
`docs/securite/socle-commun-rendevo.md` ; suite d'EXP-12, chantier 27). **Aucune migration.**

- `scripts/backup.sh` ne copie plus les données de `django_session` (sessions déjà passées par la double
  authentification, qu'une copie volée ou une restauration ferait revivre) ni de `core_sessionagent` (adresse IP et
  appareil, gardés seulement le temps de la session). Après une restauration, les agents se reconnectent. La copie
  hors du serveur (`seniors-copie-hors-serveur`) exclut désormais aussi `core_sessionagent`.
- Empreinte SHA-256 écrite avec chaque copie (`seniors-….dump.sha256`, avant que la copie prenne son nom définitif),
  retirée avec elle à la fin de la durée de conservation. Sa vérification automatique à la restauration revient au
  chantier de la restauration (`restore.sh`).
- Relevés du serveur (`collecter-infos.sh`, fiche des valeurs, `verifier-installation.sh`) : les copies seulement.
- Procédure de mise à jour : liste des versions qui ne changent pas la base remise juste (1.15.0 oui, 1.16.0 non).

## [1.18.0] — 2026-12-21

**Droits et traçabilité des textes d'e-mails** (audit du 21 décembre 2026, constats DRO-05, DRO-06, DRO-11 et
DRO-12). **Une migration de la base** (`core 0041` : un réglage ajouté, vide, avec sa valeur en base) ; l'ancienne
version fonctionne avec.

- **Absences et inscription par secteur (DRO-05).** La liste des absences répétées ne montre que les personnes qui ont
  une absence comptée ou une inscription « à confirmer » sur une activité que l'agent peut lire, et seulement ces
  séances ; le nombre reste celui de la règle (toutes activités, RG-21). Le détail des absences d'une personne demande
  l'accès à sa fiche. L'écran « inscrire une personne » ne montre que ses inscriptions à venir sur les activités
  lisibles, et un conflit d'horaire avec une activité que l'agent ne voit pas ne la nomme plus. La règle RG-23 doit
  être revue par le Service Seniors.
- **Textes des e-mails surveillés (DRO-06).** L'ancien et le nouveau objet et texte sont notés au journal à chaque
  changement du texte d'un e-mail, à la création et à la suppression d'un e-mail, et à chaque changement de la page
  « Vos données personnelles » ; l'écran du journal les montre (« Voir l'ancien et le nouveau texte »). Chaque
  administrateur actif et le délégué à la protection des données reçoivent un avis par la file d'envoi, avec les deux
  textes. L'adresse du DPO se règle dans « Modifier le texte Vos données personnelles », par le DPO ou
  l'administrateur ; vide, seuls les administrateurs sont prévenus ; quand elle change, l'ancienne est prévenue.
  Bouton **« Rétablir le texte d'origine »** pour les e-mails du service.
- **Recherche du suivi des e-mails (DRO-11).** La recherche sur l'adresse exacte du destinataire n'est faite que pour
  un compte qui voit toutes les coordonnées.
- **Écran laissé ouvert (DRO-12).** Le serveur donne à chaque page la durée d'inactivité réglée ; sans geste sur
  l'écran pendant ce temps, la page se masque derrière « Session terminée » (rien n'est effacé de la tablette). Script
  commun `core/static/core/fin-de-session.js`, prévu pour un avertissement avant la fin ; test de bout en bout
  `e2e/fin_de_session.js`.
- Guides de l'agent, de l'animateur, de l'administrateur et du DPO, mesures de sécurité, exigences, procédures et
  procédure d'exploitation : version 1.18.0.

## [1.17.0] — 2026-12-21

**Connexion sans indice sur les comptes, liens de mot de passe plus courts, annuaire chiffré** (audit du 21 décembre
2026, constats AUT-05, AUT-06 et AUT-07). **Aucune migration de la base.**

- **La page de connexion ne dit plus si un compte existe (AUT-05)** : un seul message, « Connexion refusée : vérifiez
  l’adresse e-mail et le mot de passe… », pour une adresse inconnue, un compte désactivé, un compte suspendu (même avec
  le bon mot de passe), un compte relié à Microsoft ou à l'annuaire, un mauvais mot de passe et un annuaire qui ne
  répond pas (la panne reste notée au journal pour l'administrateur). Même travail dans tous les cas : un mot de passe
  vérifié contre une empreinte et l'essai compté pour l'adresse IP (sur l'appareil reconnu du compte, pour l'appareil).
  Le message renvoie, pour tous, vers le bouton Microsoft quand il existe. Le mot de passe d'un compte suspendu n'est
  pas vérifié (jamais envoyé à l'annuaire) et sa suspension ne s'allonge pas.
- **Lien « mot de passe oublié » valable 1 heure (AUT-06)**, invitation toujours 3 jours : deux générateurs de jetons
  distincts (`accounts/jetons.py`), un lien de l'un ne passe jamais pour l'autre. Les invitations déjà envoyées restent
  valables jusqu'à leur terme. Déjà en place : un lien par compte toutes les 15 minutes et trois par heure, lien hors
  des journaux de nginx et masqué dans ceux de l'application. `docs/securite/mesures.md` corrigé.
- **Annuaire : StartTLS, et liaison en clair limitée dans le temps (AUT-07)**. `SENIORS_LDAP_TLS=starttls` (adresses
  `ldap://`, port 389) : la liaison passe en chiffré, certificat et nom du serveur vérifiés, avant tout envoi d'un nom
  ou d'un mot de passe ; refus de StartTLS ou certificat inconnu : rien n'est envoyé, jamais de repli en clair. Question
  ajoutée à l'installation et à `./deploy/regler-annuaire.sh` ; les réglages StartTLS de Rendevo sont repris tels quels
  (ils devenaient LDAPS). `SENIORS_LDAP_TLS=non` exige désormais `SENIORS_LDAP_EN_CLAIR_JUSQUAU` (AAAA-MM-JJ, trois mois
  au plus) : sans elle ou passé cette date, la connexion par l'annuaire est fermée. La mise à jour fixe cette date à
  90 jours pour une installation déjà réglée sans chiffrement, et l'annonce ; l'accueil de l'administration la rappelle
  à qui gère les comptes ou les paramètres. Fichier de réponses : `LDAP_STARTTLS`, `LDAP_EN_CLAIR_JUSQUAU` ; un fichier
  avec `LDAP_SANS_CHIFFREMENT=oui` sans date fait s'arrêter `install.sh --oui` (date à ajouter), et un serveur écrit
  `ldap://` sans autre réponse est réglé en StartTLS. Essais faits sur un annuaire local de test (slapd) : connexion
  StartTLS, certificat d'une autre autorité et nom de serveur différent refusés, aucun mot de passe lisible sur le fil.

## [1.16.0] — 2026-12-21

**Droits des personnes** (audit du 21 décembre 2026, constats RGP-10, RGP-11 et RGP-13). **Une migration de la base**
(`core 0040` : état « utilisation limitée » de la fiche, deux types de demande ajoutés) ; l'ancienne version
fonctionne avec. Le texte d'information validé par le DPO et la base légale ne changent pas.

- **Fiche vue par un animateur (RGP-10).** Un animateur qui n'a pas accès aux fiches ne voit plus, sur la fiche de
  ses inscrits, que ce qui concerne les activités qu'il anime : séances à venir, historique, présences, absences,
  motifs de retrait et lignes « À contacter ». La fiche le dit (« Seulement les activités que vous animez »). Un
  compte qui a accès aux fiches voit tout, comme avant. Le seuil des absences répétées compte toujours toutes les
  activités. La collectivité doit revoir le profil « Animateur » livré.
- **Copie des données lisible (RGP-11).** « Préparer la copie de ses données » produit une page en français simple,
  à imprimer ou à enregistrer en PDF : fiche, adhésions, inscriptions, présences, e-mails reçus, demandes de contact,
  demandes sur ses données, historique, avec des dates lisibles. Le jeton et toute adresse de lien personnel sont
  retirés (y compris dans le texte des e-mails reçus) : la copie ne permet pas d'agir au nom de la personne. Un
  fichier JSON sans lien reste disponible pour le service seulement (« Fichier pour un autre logiciel »,
  réversibilité prévue par la convention de mise à disposition).
- **Actions par formulaire.** Sur la page « Données personnelles » d'une fiche, toutes les actions (copie, fichier,
  anonymisation, réponse, limitation) sont envoyées par formulaire : une adresse ouverte ou rechargée ne fait rien.
  Préparer la copie ne traite plus la demande d'elle-même : bouton séparé **« Réponse envoyée »** (qui remplace
  « Marquer comme traitée »), noté au journal.
- **Identité vérifiée avant l'anonymisation.** La case « J'ai vérifié l'identité de la personne » est obligatoire ;
  la vérification est notée au journal. La page rappelle de vérifier l'identité avant toute réponse. La procédure
  de vérification est fixée par le DPO.
- **Absences répétées (RGP-10).** Le même animateur ne voit dans « Absences répétées » que ses inscrits (« Seuil
  atteint », sans le nombre d'absences prises ailleurs) et, dans le détail, leurs absences dans ses activités ; le
  détail d'une autre personne lui est refusé.
- **Limitation et opposition (RGP-13).** Deux demandes ajoutées sur la page « Mes données » du lien personnel :
  « Limiter l'utilisation de mes données » et « M'opposer à l'utilisation de mes données ». Nouvel état
  **« Utilisation limitée »** d'une fiche, posé et levé par le DPO ou un administrateur seulement, noté au journal :
  fiche en lecture seule (ni modification, ni renouvellement, ni réactivation), aucun e-mail (ceux en attente ne
  partent pas ; un message d'information passe par « À contacter »), aucune nouvelle inscription (ni depuis la liste
  d'attente, ni sur place ; elle n'est plus proposée dans les listes). Ses inscriptions déjà faites restent ; la
  bascule du 1er janvier ne la désactive pas ; les rappels et e-mails automatiques attendent la levée. Un
  enregistrement de la fiche fait en même temps ne peut pas effacer la limitation. La copie et le fichier des
  données indiquent la limitation. Le texte d'information n'est pas modifié : le DPO
  l'adapte lui-même dans l'outil s'il le souhaite.
- Guides de l'administrateur et du DPO, exigences ; procédures et procédure d'exploitation (Word) : version 1.16.0.

## [1.15.0] — 2026-12-21

**Scripts d'exploitation plus sûrs, export complet, fins de support** (audit du 21 décembre 2026, constats EXP-09 à
EXP-13). **Aucune migration**, aucun changement des écrans.

- **Mise à jour** (EXP-09) : si `deploy/upgrade.sh` s'arrête en cours de route, il affiche `MISE À JOUR ARRÊTÉE
  pendant : …`, la version en service et la commande à lancer (`rollback.sh --restaurer-base` seulement si les
  migrations de ce lancement ont commencé). L'envoi des e-mails et les tâches de la nuit sont arrêtés pendant les
  migrations, puis remis en route. Une version qui ne démarre pas suit le retour automatique ; le retour remet aussi
  les services systemd et les commandes de l'ancienne version. Les 3 dernières versions installées sont gardées dans
  `/opt/seniors/releases`, les plus anciennes retirées.
- **Retour arrière** : `rollback.sh` prévient quand la mise à jour a modifié la base et demande confirmation avant de
  revenir au code seul ; il remet les services et les commandes de la version remise en service.
- **Tout effacer** (EXP-10) : `desinstaller.sh` arrête l'application puis fait une **dernière copie chiffrée** de la
  base dans `/root/seniors-derniere-copie-<date>.dump.chiffre` (phrase de passe tapée deux fois, openssl AES-256,
  relue en entier) avant toute suppression ; si elle échoue, rien n'est supprimé. Les sauvegardes du serveur sont
  gardées par défaut (`--supprimer-sauvegardes` pour les effacer). Procédure : vérifier d'abord qu'une copie hors du
  serveur de moins de 24 heures existe (`seniors-copie-hors-serveur --etat`).
- **Export complet des données** (EXP-11, réversibilité) : `seniors-manage exporter_tout > fichier.zip` (root), une
  archive ZIP avec un fichier CSV par table métier (séparateur « ; », UTF-8, en-têtes en français) et un
  `LISEZMOI.txt` ; sans mot de passe, double authentification, jeton ni adresse IP ; cellules qui ressembleraient à
  une formule de tableur neutralisées ; export noté au journal.
- **Copie de la nuit** (EXP-12) : place libre vérifiée avant de commencer (500 Mo, ou deux fois la dernière copie),
  restes d'une copie interrompue retirés, une seule copie à la fois, copie gardée seulement si elle contient des
  données. Copie **toutes les heures** pendant les heures d'ouverture possible, désactivée par défaut :
  `./deploy/regler-sauvegarde.sh --activer` (heures et jours réglables ; copies gardées 48 heures ; alerte de panne et durcissement systemd comme la copie de la nuit).
- **Fins de support** (EXP-13) : partie G de la procédure d'exploitation, avec le calendrier vérifié sur les pages
  officielles, en section 12 (Django 5.2 : avril 2028 ; Debian 13 : 9 août 2028, LTS jusqu'au 30 juin 2030 ; PostgreSQL 17 :
  8 novembre 2029 ; Python 3.13 : octobre 2029) et le passage à Debian 14 et à la version suivante de PostgreSQL
  (`pg_upgradecluster`), à essayer d'abord sur la machine de recette. DAT, section 5 : renvoi vers cette partie.
- Procédure d'exploitation : la base de données décrite juste (versions qui la changent), retour arrière, partie B,
  partie F, section 10 (export), annexe 2. Procédure Word : partie 3 (dernière copie, copie hors du serveur de moins
  de 24 heures) et numéro 1.15.0.
- Retour arrière : seuls les services qui lancent un programme de l'application sont retirés quand la version remise
  en service ne les connaît pas ; le pare-feu local (`seniors-parefeu.service`) reste en place.
- Procédure de mise à jour, « Revenir à la version précédente » : liste des versions qui changent la base remise
  juste (numéros changés avec celui de la version) ; la ligne `Site nginx` apparaît à la première mise à jour vers
  1.5.2 ou après.

## [1.14.0] — 2026-12-21

**Sécurité des connexions** (audit du 21 décembre 2026, constats AUT-01, AUT-02, AUT-03, AUT-04, DRO-04, DRO-10 et
INT-01). Qui connaissait le mot de passe d'un compte pas encore activé y installait son propre téléphone ; n'importe
qui pouvait bloquer un agent en tapant de faux mots de passe ; des essais de mots de passe en série passaient sous
toutes les limites ; les sessions survivaient à une désactivation suivie d'une réactivation. **Une migration de la
base** (`core 0039` : colonnes et tables ajoutées, avec leur valeur en base) ; l'ancienne version fonctionne avec.
**Après la mise à jour, chacun se reconnecte une fois.**

- **Double authentification activée par un lien reçu par e-mail** (AUT-01) : le téléphone ne s'installe qu'après
  avoir ouvert, dans le même navigateur, le lien d'activation (ou, compte local, le lien pour choisir son mot de
  passe), dans les 72 heures qui suivent la création du compte, le renvoi du lien d'accès ou la réinitialisation ;
  ensuite, l'administration renvoie le lien (« Renvoyer » sur la fiche, qui dit jusqu'à quand le lien est valable).
  Lien à usage unique, jamais enregistré (fabriqué au moment de l'envoi, par la file d'envoi), hors des journaux.
  Comptes de l'annuaire et Microsoft : le lien est joint à l'e-mail d'accès. Avis de sécurité à l'agent à chaque
  activation (avec l'adresse IP) et à chaque réinitialisation ; activation notée au journal avec l'adresse IP.
  `createadmin`, `lienmotdepasse`, `resetmfa` et `seed_demo` ouvrent l'activation (et affichent le lien). Comptes
  créés depuis moins de 72 heures : l'activation reste ouverte ; les autres comptes pas encore activés ont besoin d'un
  nouveau lien.
- **Appareil reconnu** (AUT-02) : après une connexion complète (mot de passe et code), un cookie signé reconnaît
  l'appareil pour 90 jours. Sur cet appareil, ni la suspension du compte, ni la limite par adresse, ni le frein
  global ne s'appliquent ; l'appareil a son propre plafond (10 essais par quart d'heure, 30 par jour). Un compte
  limité au pointage a la même protection sur une tablette reconnue. Un compte de l'annuaire reste suspendu après
  3 échecs (protection de son compte Windows). Bouton **« Débloquer »** sur la fiche du collègue.
- **Mots de passe faciles à deviner refusés** (AUT-03) : liste française de mots de passe courants, mots du contexte
  (Seniors, Montluçon, mairie, l'année, azerty, motdepasse…), même déguisés (chiffres ou signes ajoutés, 0 pour o…),
  répétitions et suites, et 10 702 mots de passe compromis connus (empreintes SHA-1 livrées, tirées de SecLists,
  licence MIT ; la DSI peut en poser un fichier plus complet : `SENIORS_EMPREINTES_COMPROMISES`). Aucun appel
  extérieur.
- **Connexion sans code limitée** (AUT-04) : un profil limité au pointage dont la double authentification est
  facultative ne s'en passe plus que depuis le réseau de la collectivité ou une tablette reconnue ; ailleurs, le code
  est demandé. Avertissement rouge sur l'écran du profil.
- **Sessions fermées** (DRO-04, DRO-10) : numéro de version des sessions sur chaque compte, vérifié à chaque page.
  Toutes les sessions d'un compte (local, annuaire ou Microsoft) sont fermées à la désactivation, à la
  réinitialisation de la double authentification ou du mot de passe par lien, au changement d'adresse ou de mode de
  connexion et à la perte d'un droit. La fiche du collègue liste ses sessions ouvertes (date, dernière activité,
  adresse IP, appareil) avec **« Fermer toutes les sessions »**. Procédure « Tablette perdue » dans le guide de
  l'administrateur. Fonction unique à réutiliser : `core/services/sessions.py`, `fermer_toutes_les_sessions`.
- **Frein aux essais en série** (INT-01) : les échecs de connexion de tout le site sont comptés sur une heure ; au-delà
  de 30, chaque réseau (/24, /48 en IPv6) n'a plus droit qu'à un essai de mot de passe toutes les 3 à 30 secondes
  depuis un appareil non reconnu. Jamais freinés : les appareils reconnus et le réseau de la collectivité. Alerte au
  journal et par e-mail (au plus une par heure) à l'adresse réglée par l'administrateur, sinon à tous les
  administrateurs. Mesuré sur une copie locale : 60 essais sur 30 comptes, aucun refusé avant ; ralentis et
  l'administrateur prévenu après. Échecs comptés par réseau /64 en IPv6 ; un essai sur un compte suspendu compte.
- **« Régler les paramètres » → « Sécurité des connexions »** (administrateur seul) : adresse des alertes de sécurité,
  plages d'adresses du réseau de la collectivité (contrôlées : ni trop larges, ni locales, ni celle du frontal).
- Guides de l'agent et de l'administrateur, mesures de sécurité, configuration, licences (SecLists), socle commun avec
  Rendevo ; procédures et procédure d'exploitation (Word) : version 1.14.0.
## [1.13.1] — 2026-12-21

**Contrôle des saisies, serveur durci** (audit du 21 décembre 2026, constats INJ-01, INJ-02, INJ-03, SRV-04, SRV-05,
SRV-06, SRV-07 et SRV-09). Aucune migration de la base ; l'ancienne version fonctionne avec.

- **Retour après « Confirmer » ou « Justifié / Non justifié »** : seule une page de l'application est acceptée,
  jamais un autre site (`//site-externe`, `https://…`).
- **Adresses mal formées** : un identifiant qui n'en est pas un, une date hors de 2000 à 2100 ou un caractère nul dans
  une recherche donnent la page par défaut ou un refus propre, plus une erreur du serveur (suivi des e-mails,
  accueil, semaine des activités, statistiques, journal, ajout sur place, pointage hors connexion, profils).
- **Nom du service sur une seule ligne** (« Régler les paramètres ») ; l'objet de l'e-mail du lien de pointage est
  toujours remis sur une ligne.
- **Mode débogage refusé** au démarrage en production et en recette (`SENIORS_DEBUG`).
- **Correctifs de sécurité de Debian automatiques dès l'installation** (étape 1), comme `seniors-mise-a-jour-systeme` ;
  `./deploy/install.sh --sans-correctifs-automatiques` si la DSI applique ses propres règles.
- **Services durcis** : la copie de sécurité de la nuit tourne en root mais réduite au strict nécessaire (écriture dans
  `/var/backups/seniors` seulement, changement d'utilisateur pour `pg_dump`, aucune adresse réseau) ; l'application
  n'a plus de mémoire à la fois modifiable et exécutable. En option, l'application ne joint que ce serveur, le relais
  d'envoi des e-mails, l'annuaire et les serveurs de noms : `./deploy/regler-systeme.sh --filtrer-sorties` (pas avec
  la connexion par le compte Microsoft ; mis à jour par `install.sh --messagerie` et `--annuaire`).
- **nginx** : version cachée aussi sur le port 80 ; visites sans le nom du site (balayage des adresses IP) refusées
  sans réponse ni certificat, à la place du site par défaut de Debian (sauf si un autre site du serveur, comme
  Rendevo, joue déjà ce rôle) ; délais de réception de 15 s ; en-tête `X-Forwarded-Proto` plus envoyé en double ;
  HSTS aussi sur les réponses que nginx sert seul (fichiers statiques, refus, page d'erreur), jamais en double. La
  mise à jour ajoute ces réglages au site nginx en place (contrôle `nginx -t`, ancien site gardé).
- **Mémoire** : nombre de processus et limites de mémoire expliqués (`docs/exploitation/configuration.md`) : 150 Mio de
  plus par processus ou fil en plus, sans baisser le coût d'Argon2.
- Procédure d'exploitation (Word) : adresse IP de l'annuaire remise à `10.1.10.154` (le changement de version l'abîmait depuis la 1.11.0 : `10.1.11.054`, puis `10.1.12.054`…) ; `scripts/changer-version-procedure-word.py` ne remplace plus que le numéro de version entier.
- Procédures et procédure d'exploitation : version 1.13.1.

## [1.13.0] — 2026-12-21

**Lien personnel des e-mails à durée limitée** (audit du 21 décembre 2026, constat PUB-02). Le lien d'annulation d'une
personne fonctionnait tant que sa fiche existait et montrait son emploi du temps. **Une migration de la base**
(`core 0038`, deux réglages et un e-mail ajoutés, avec leur valeur en base) ; l'ancienne version fonctionne avec.

- **Le jeton n'est plus dans l'adresse affichée** : ouvrir le lien de l'e-mail (`/annuler/<jeton>/`) ouvre une
  session, puis la page s'affiche à `/annuler/` (et « Mes données » à `/annuler/mes-donnees/`). L'historique du
  navigateur ne garde pas le jeton ; aucun formulaire n'est accepté à l'adresse avec le jeton. La session dure deux
  heures au plus, ne garde que la fiche et l'empreinte du jeton, et cesse de fonctionner dès que le lien est remplacé
  ou expire. Un formulaire resté ouvert sur la page d'une autre personne (deux liens ouverts dans le même navigateur)
  n'agit pas.
- **Durée de validité** : le lien fonctionne jusqu'à 30 jours après la dernière séance citée dans un e-mail qui le
  contient (au moins 30 jours après l'envoi) ; chaque nouvel e-mail le prolonge. Un lien expiré ne fonctionne plus
  jamais : l'e-mail suivant en contient un nouveau. La page de la personne et son écran « Données personnelles »
  disent jusqu'à quand il fonctionne ; l'export de ses données aussi.
- **Réglable par le DPO ou l'administrateur seulement**, en bas de « Répondre à une demande sur les données
  personnelles » (de 1 à 365 jours, 30 par défaut). Une durée allongée ne remet jamais un lien expiré en service ;
  aucun autre écran ne peut la changer. Changement noté au journal.
- **E-mail « Confirmation d'une annulation faite avec le lien »**, après chaque annulation ou sortie d'une liste
  d'attente faite avec le lien : court, sans le lien, mis dans la file d'envoi (jamais envoyé pendant la requête).
  Toujours envoyé (si ce n'était pas la personne, elle l'apprend ainsi) ; son texte se règle dans « Régler les
  e-mails ».
- Un e-mail préparé pendant qu'un agent corrige l'adresse d'une fiche ne part jamais à l'ancienne adresse avec le
  nouveau lien ; une fiche ouverte sur un autre écran ne défait pas un changement du lien
  (`core/services/lien_personnel.py`, seul module qui crée, cherche ou remplace le jeton).
- Fiches existantes : leur lien fonctionne encore 30 jours après leur dernière séance, puis plus jamais.
- Guides de l'administrateur et du DPO, mesures de sécurité, exigences, architecture ; procédures et procédure
  d'exploitation (Word) : version 1.13.0.

## [1.12.0] — 2026-12-21

**Alertes de panne et copie hors du serveur chiffrée** (audit du 21 décembre 2026, constats EXP-01 et EXP-02).
**Une migration de la base** (`core 0037`, un réglage ajouté avec sa valeur en base) ; l'ancienne version fonctionne
avec. Le branchement sur l'outil de supervision et sur l'outil de sauvegarde de la DSI, et la durée de reprise, sont
décidés et réglés par la collectivité et la DSI (`docs/exploitation/supervision.md`).

- **Alertes de panne** : les unités `seniors`, `seniors-emails`, `seniors-quotidien` et `seniors-sauvegarde` lancent
  `seniors-alerte@<unité>.service` quand elles échouent (`OnFailure=`). L'alerte est toujours écrite dans le journal
  du système (`journalctl -t seniors-alerte`), puis envoyée par e-mail, directement par le relais (sans la file
  d'envoi), aux **adresses réglées dans « Régler les paramètres »** par le Service Seniors ou un administrateur ;
  si la base ne répond plus, les adresses relevées la nuit précédente servent ; si la messagerie est en panne, le
  journal le dit. Une même alerte au plus une fois par heure ; aucune donnée de participant. Tant que l'adresse n'est
  pas renseignée, « Je veux… » le rappelle à qui règle les paramètres. Le site est déclaré en panne après 10 échecs
  de démarrage en 15 minutes (avant, il redémarrait sans fin sans prévenir personne).
- **État de la nuit pour la supervision** : après les tâches de la nuit et après la sauvegarde,
  `scripts/etat-supervision.sh` écrit `/var/lib/seniors/etat-supervision.txt` (âge de la dernière sauvegarde, copie
  hors du serveur, e-mails en attente depuis plus d'une heure, place libre, fin du certificat) et alerte s'il trouve
  un problème. `seniors-controle-supervision` le lit pour l'outil de la DSI (format des greffons Nagios : NRPE,
  Zabbix, Centreon…), avec `/sante`. `verifier-installation.sh` contrôle les alertes et signale « à faire » la copie
  hors du serveur et l'adresse des alertes.
- **Copie hors du serveur** : `seniors-copie-hors-serveur`, repris de Rendevo. Deux fichiers chiffrés (AES-256, clé
  dérivée par PBKDF2 d'une phrase de passe tapée à l'écran, jamais écrite sur le serveur ni dans le dépôt) : les clés
  de `/etc/seniors` et une sauvegarde de la base faite à l'instant, **sans la table des sessions** ; empreintes SHA-256
  déposées avec eux et vérifiées avant l'ouverture. Dépôt dans le dossier personnel d'un compte, sans qu'un lien
  symbolique de ce compte puisse détourner une écriture de root. `--fait` note la date (alerte au-delà de 8 jours),
  `--dsi` note que l'outil de sauvegarde de la DSI récupère chaque nuit `/var/backups/seniors` et `/etc/seniors`,
  `--ouvrir` déchiffre une copie pour une reconstruction.
- Documentation : `supervision.md` (alertes, état de la nuit, branchement de l'outil de la DSI ; un e-mail est
  abandonné environ 16 h 20 après le premier essai), procédure d'exploitation partie F (copie chaque semaine, alertes)
  et section 9, `sauvegarde-restauration.md` (copie hebdomadaire ou récupération nocturne par la DSI),
  `docs/securite/mesures.md` et `socle-commun-rendevo.md` mis en accord avec ce qui est fait. Procédures au numéro
  1.12.0.

## [1.11.0] — 2026-12-21

**Relais de la DSI plus sûr et liens personnels hors des journaux** (audit du 21 décembre 2026, constats SRV-02,
SRV-03 et PUB-01). **Aucune migration de la base.** Le site nginx n'est pas récrit par la mise à jour : relancer
`./deploy/regler-ouverture.sh` après elle (Entrée garde les réponses) ; la mise à jour le rappelle.

- **Derrière le relais, le serveur ne sert que le relais** (et lui-même) : toute autre machine du réseau reçoit un
  refus (403), même sans pare-feu. Le filtrage regarde l'adresse qui ouvre la connexion (`$realip_remote_addr`) :
  un `allow`/`deny` aurait vu l'adresse du visiteur retrouvée grâce au relais et refusé tout le monde.
- **Protocole du visiteur transmis, plus forcé** : `X-Forwarded-Proto` vient du relais (et du serveur lui-même),
  « http » par défaut ; une visite que le relais laisserait passer en HTTP est renvoyée vers HTTPS par l'application.
- **Liaison relais → serveur en HTTPS, proposée et recommandée** : nginx du serveur écoute en 443 avec un certificat
  interne (délivré par la DSI, ou créé sur le serveur, que le relais accepte), avec les réglages TLS de `seniors.conf`.
  Question « Liaison entre le relais et ce serveur » dans l'installation et `regler-ouverture.sh`, option
  `--liaison https|http`, réponse `RELAIS_LIAISON` gardée. En HTTP : seulement sur un réseau dédié, isolé des postes,
  écrit dans le dossier d'exploitation (rappelé par les scripts et `verifier-installation.sh`). Un fichier de réponses
  d'une version précédente garde la liaison en HTTP (le relais est réglé ainsi).
- **Liens personnels hors des journaux d'accès, même refusés** (refus 403, renvoi vers HTTPS, erreur 400) ; le port 80
  sans relais écrit dans le journal du site, plus dans le journal général de nginx. Lignes à coller dans l'onglet
  « Advanced » du relais (affichées par `seniors-infos-relais`) pour que ses journaux ne les gardent pas non plus.
- **Pare-feu local facultatif** (nftables) proposé à la fin de `./deploy/regler-ouverture.sh`, jamais avec `--oui` :
  refus par défaut ; site depuis le relais seulement (443 ou 80), ou 80 et 443 pour tous sans relais ; SSH et ports
  indiqués depuis le réseau d'administration. Gardé seulement si une nouvelle connexion SSH marche (sinon retiré tout
  seul au bout de 3 minutes, même si la session est coupée) ; rechargé au démarrage par `seniors-parefeu.service` ;
  suit ensuite les changements d'ouverture avec le même accès SSH ; retiré par la désinstallation.
- `verifier-installation.sh` contrôle le filtrage (refus d'une autre machine, renvoi vers HTTPS d'une visite annoncée
  en HTTP), la liaison, le certificat interne et le pare-feu local ; essais avec un vrai nginx dans les tests.

## [1.10.1] — 2026-12-21

**Accessibilité de finition** (audit du 21 décembre 2026, constats ACC-09 à ACC-13). **Aucune migration** ; rien ne
change dans la base.

- **Petits écrans (ACC-09)** : à 320 px, plus de débordement sur les statistiques (les cartes et les chiffres passent
  sur une colonne sous 480 px) ni sur la fiche d'un participant. `overflow-x:hidden` du corps de page remplacé par
  `overflow-x:clip`.
- **Boutons « Je ne pourrai pas venir » distincts (ACC-10)** sur la page publique d'annulation : chacun annonce
  l'activité et la date pour le lecteur d'écran (texte masqué), sans rien changer à l'écran. Seul le bouton est touché.
- **Structure lisible au lecteur d'écran (ACC-11)** : séances du jour, liste des participants et historique de la fiche
  deviennent de vraies listes (rendu inchangé) ; les noms d'activités sont des titres de niveau 3 (séances du jour,
  statistiques, page d'annulation) ; un seul titre de niveau 1 sur la fiche d'un participant.
- **Fenêtre de confirmation (ACC-12)** : le récapitulatif (par exemple la liste des absents) est lu avec la fenêtre.
- **Contrôle automatique (ACC-13)** : `e2e/accessibilite.js` passe axe-core sur 15 pages, à 1280 et à 800 px, et
  échoue au moindre défaut grave ou critique (mode d'emploi en tête du fichier ; `e2e/session_demo.py` prépare la
  session sur une copie locale). Premier passage : un seul défaut, répété sur toutes les pages — le lien « Mon compte »
  de l'en-tête dont le nom ne reprenait pas le texte affiché ; corrigé (il annonce maintenant les initiales, le nom et
  le profil, puis « mon compte »). Pas de contrôle dans l'intégration continue pour l'instant : il demande une copie
  locale préparée.

## [1.10.0] — 2026-12-21

**Droits resserrés** (audit du 21 décembre 2026, constats DRO-01, DRO-02 et DRO-03). **Une migration de la base**
(`core 0036` : un réglage ajouté avec sa valeur en base, profil « Responsable » ajouté, droits des comptes « Agent »
resserrés) ; l'ancienne version fonctionne avec.

- **Cloisonnement par site (DRO-01).** Être animateur d'une activité compte comme un droit (voir ses séances, les
  pointer, lire la fiche de ses inscrits) dans « qui règle qui » et « Voir comme » : une personne limitée à un site
  ne règle plus le compte d'un animateur d'un autre site et ne le voit plus comme lui. Les animateurs se choisissent
  parmi les comptes que l'on peut régler, sur les activités dont on peut modifier les séances ; une activité ne
  change de site que si on peut la modifier des deux côtés. Un lien de pointage ne s'ouvre que sur des activités que
  la personne connectée peut modifier ; celui d'un intervenant qui pointe une autre activité ne se règle ni ne
  s'envoie (il peut toujours être rendu inutilisable).
- **Profil « Agent » restreint (DRO-02).** Il ne gère plus les comptes, ni les paramètres et textes des e-mails, ni
  le journal. Nouveau profil **« Responsable »** (comme un agent, plus les comptes des collègues et le journal),
  donné par l'administrateur seulement. Seul l'administrateur donne les droits « Comptes et droits »,
  « Paramètres et textes des e-mails » et « Données personnelles », et change l'adresse e-mail, le mode de
  connexion ou le compte de l'annuaire ou de Microsoft d'un compte. Un **avis de sécurité** sans lien part, par la
  file d'envoi, à l'adresse du compte (l'ancienne si elle change) lors d'un changement d'adresse, de mode de
  connexion ou d'une réinitialisation de la double authentification. À la mise à jour, les comptes au profil
  « Agent » qui ne sont pas administrateurs perdent ces trois droits, s'il reste un administrateur ; chaque retrait
  est noté au journal. L'administrateur peut rendre un droit s'il le décide.
- **Liens autorisés (DRO-03).** Textes des e-mails, e-mails créés, texte « Vos données personnelles », coordonnées
  du service, déclaration d'accessibilité, noms et adresses repris dans les e-mails, motif d'annulation : toute
  adresse de site hors de cnil.fr, de l'adresse de l'application et des **domaines autorisés dans les liens**
  (« Régler les paramètres », administrateur seulement) est refusée à l'enregistrement. Sur la page publique, une
  adresse hors de la liste s'affiche sans lien. Les textes enregistrés avant la mise à jour sont vérifiés à leur
  prochain enregistrement.
- Guides de l'administrateur, mesures de sécurité, exigences, procédures et procédure d'exploitation : version
  1.10.0.

## [1.9.0] — 2026-12-21

**Dépendances maintenues, mot de passe de démonstration, comptes partagés, signalement des failles, chaîne de
construction** (audit du 21 décembre 2026, constats CHA-05 à CHA-10). **Deux migrations de la base** (`core 0034` :
trois réglages ajoutés, avec leur valeur en base ; `core 0035` : sur une recette seulement, voir ci-dessous) ;
l'ancienne version fonctionne avec.

- **Bibliothèques à jour (CHA-05)** : gunicorn 27.0.1 (au lieu de 23) et psycopg 3.3.10 (au lieu de 3.2), toute la
  suite de tests passée. `packaging` n'est plus livré (gunicorn 27 n'en dépend plus) : 12 roues.
  `gunicorn.conf.py`, livré avec le code, coupe la prise de commande de gunicorn (apparue en version 25) : rien ne se
  crée sur le serveur, et un retour à une version précédente reste possible. Dossier d'exploitation, section 11 :
  passage à Django 6.2 (LTS) avant avril 2028, risque de ldap3 (plus de nouvelle version depuis 2021) et remplaçants
  possibles, à décider par la collectivité.
- **Comptes partagés avec le conservatoire (CHA-06)** : `scripts/exporter-annuaire-conservatoire.sh` ne recopie plus
  le mot de passe du compte de service par défaut (il se tape sur le serveur d'Activités Seniors ;
  `--avec-mot-de-passe` pour l'ancien comportement, à éviter). La reprise des réglages du conservatoire rappelle que
  le compte est partagé. Dossier d'exploitation, section 11 : la DSI crée un compte de service d'annuaire (lecture
  seule, non nominatif) et un compte sur le relais propres à Activités Seniors, et note la date de chaque changement
  de leur mot de passe.
- **Mot de passe de démonstration (CHA-07)** : `seed_demo` tire un mot de passe au hasard pour chaque compte de
  démonstration, l'affiche une seule fois et remet leur double authentification à zéro. Refusé si l'adresse du site
  (`SENIORS_SITE_URL`) n'est pas interne, sauf `--acces-filtre` (recette filtrée par adresse IP).
  `--nouveaux-mots-de-passe` en donne de nouveaux sans recharger les données. Migration `core 0035` : sur une base où
  les données de démonstration ont été chargées, les trois comptes de démonstration perdent leur ancien mot de passe
  public (sessions fermées) ; en obtenir de nouveaux avec `seniors-manage seed_demo --nouveaux-mots-de-passe`.
  Procédure d'installation : une recette n'est jamais ouverte sur Internet, ou alors filtrée par adresse IP.
- **Signaler une faille (CHA-09)** : `SECURITY.md` renvoie au contact de sécurité de la mairie. Le contact (adresse du
  RSSI), le délai de première réponse et la date de validité se renseignent dans « Régler les paramètres » ; ils sont
  publiés à `/.well-known/security.txt` (RFC 9116). Tant que le contact ou la date manque, l'adresse répond 404 et
  l'écran des paramètres le rappelle aux administrateurs ; une date passée est signalée.
- **Chaîne de construction (CHA-10)** : intégration continue avec les actions GitHub et l'image PostgreSQL épinglées
  par leur empreinte ; outils de développement avec leurs empreintes (`requirements-dev.in` → `requirements-dev.txt`,
  installés avec `--require-hashes`). Le kit contient l'inventaire des bibliothèques au format CycloneDX
  (`documentation/inventaire-logiciel-CycloneDX.json`, fait par `cyclonedx-py` depuis `requirements.txt`), et
  `scripts/build_release.sh` écrit l'empreinte SHA-256 du kit dans `dist/kit-RESSE-<version>.zip.sha256`, à recopier
  dans la documentation de livraison.
- Procédures et procédure d'exploitation : version 1.9.0.

## [1.8.1] — 2026-12-21

**Règles sous concurrence et tâches de la nuit** (audit du 21 décembre 2026, constats COD-08, MET-05 à MET-10).
**Aucune migration.**

- **Même personne, même créneau, au même moment** (MET-05) : inscrire, confirmer, retirer, modifier ou annuler une
  séance, faire avancer une liste d'attente verrouillent d'abord, en une fois et toujours dans le même ordre, les
  fiches des personnes concernées, puis la séance. Deux inscriptions simultanées sur deux séances qui se chevauchent
  ne sont plus acceptées toutes les deux, et deux actions simultanées ne s'attendent pas l'une l'autre.
- **Correction de pointage depuis deux appareils** (MET-10) : la version de la feuille est vérifiée au moment
  d'enregistrer ; si un autre appareil l'a corrigée ou validée entre-temps, rien n'est écrasé et l'écran « Pointage
  déjà validé sur un autre appareil » montre l'écart.
- **Tâches de la nuit** (COD-08, MET-08) : chaque étape est indépendante ; une erreur est écrite dans le journal
  technique, les étapes suivantes sont faites, puis la tâche se termine en erreur (visible dans la supervision). Les
  tâches de la nuit, l'envoi des e-mails et la bascule annuelle ne tournent jamais deux fois en même temps (verrou
  consultatif de PostgreSQL) : plus de double compte au journal.
- **Bascule du 1er janvier** (MET-09) : fiche par fiche, chacune dans sa propre transaction ; l'application n'est plus
  bloquée pendant la bascule. Une fiche en erreur est notée au journal et reprise la nuit suivante ; l'année n'est
  notée comme basculée qu'une fois toutes les fiches traitées. Résultat inchangé.
- **Paramètres lus une seule fois par requête** (MET-06), relus dès qu'ils sont enregistrés ; passés en argument dans
  les boucles des règles d'inscription et d'absences.
- **Écarts de pointage hors connexion** (MET-07) : tri en base, sans charger l'historique ni les données envoyées.
- Procédure de mise à jour : les deux réglages ajoutés le sont par la 1.7.0 (la phrase citait la 1.7.1).
- Tests à deux fils sur PostgreSQL (`core/tests/test_concurrence.py`).

## [1.8.0] — 2026-12-21

**Aide en ligne et guides à jour** (audit du 21 décembre 2026, constat UTI-03). **Aucune migration** ; rien ne change
dans la base.

- **Lien « Aide » dans le menu**, pour toute personne connectée (aucun droit particulier : les guides ne contiennent
  aucune donnée). Une page par rôle : agent, animateur, administrateur, DPO, plus une **fiche d'une page pour
  l'intervenant extérieur** (bouton « Imprimer »). Les pages sont construites à partir des fichiers de
  `docs/utilisateur/` : une seule source, rien n'est recopié. Sans connexion, ces pages renvoient vers la connexion
  comme tout le reste.
- **Guides remis d'accord avec les écrans** : tâche « Intervenants et liens de pointage » et bouton « Ajouter un
  intervenant extérieur » (la case « Intervenant extérieur » n'existe plus) ; carte « Envoyer le lien » ; durée
  d'inactivité réglable (60 minutes au départ) ; tâche « Voir qui a modifié quoi (journal) ». Nouveaux guides de
  l'animateur et du DPO.
- **Processus de version** : l'étape « relire les guides » est ajoutée à « Livrer une version »
  (`docs/developpement.md`).

## [1.7.1] — 2026-12-21

**Contrôles de Rendevo repris et intégration continue à chaque envoi** (audit du 21 décembre 2026, constats COD-02
et COD-03). **Aucune migration.**

**Avant la mise à jour, si la connexion Microsoft est en service** : la DSI ajoute la revendication facultative `acct`
(type ID) dans l'inscription de l'application chez Microsoft, et `auth_time` si `SENIORS_OIDC_TRUST_MFA=1`
(`docs/exploitation/connexion-oidc.md`, étape 5). Sans `acct`, la connexion Microsoft est refusée (journal :
« Connexion Microsoft refusée », détail `acct`) ; la connexion par mot de passe reste possible.

- **Dispense du code de l'application** (`SENIORS_OIDC_TRUST_MFA=1`) : Microsoft redemande le mot de passe à chaque
  connexion (`prompt=login`, `max_age`), et le code n'est épargné que si le jeton prouve une double authentification
  faite pendant cette connexion (`amr`, `auth_time`). Avant, une session Microsoft déjà ouverte suffisait. Sans le
  réglage, Microsoft demande quel compte utiliser (poste partagé).
- **Jeton Microsoft** : en-têtes qui désigneraient une autre clé refusés, `azp`, version 2.0, comptes invités et
  personnels refusés (`acct`, `idp`), `oid` de la forme d'un GUID, dates et nonce du bon type, base64 strict.
- **Fournisseur** : points d'accès sur l'hôte de l'émetteur, PKCE S256, clés de signature filtrées et rechargées au
  plus une fois par minute, TLS 1.2 au moins ; réglages vérifiés (émetteur propre au locataire, jamais les comptes
  personnels) ; paramètre `iss` du retour (RFC 9207) et erreur du fournisseur vérifiés.
- **Annuaire** : rien n'est envoyé si le journal interne de ldap3 (qui écrit les mots de passe) est allumé ; aucune
  référence ni aucun alias suivis ; nom du serveur annoncé (SNI) ; nom affiché nettoyé ; DN et filtre vérifiés.
- **Intégration continue** (`.github/workflows/ci.yml`) lancée à chaque envoi et sur chaque demande de fusion, plus
  à la demande ; premier passage réussi sur GitHub.
- **Socle commun avec Rendevo** : `docs/securite/socle-commun-rendevo.md` (ce qui a été repris, ce qui reste à reprendre
  et par quel chantier, ce qui est à reporter dans Rendevo, plan d'un paquet partagé et versionné). Socle commun : à
  reporter dans Rendevo (dispense du code : `auth_time` de la tentative).
- Procédures et guides d'exploitation : version 1.7.1 ; section 1 de la procédure : « Nouveau en 1.7.0 » corrigé.

## [1.7.0] — 2026-12-21

**Maintenance possible sans l'auteur** (audit du 21 décembre 2026, constat EXP-03). La DSI ou un prestataire peut
corriger et livrer le logiciel seul, sans clé ni compte personnel de l'auteur (le kit n'est pas signé). **Une migration
de la base** (`core 0033`, deux réglages ajoutés avec leur valeur en base) ; l'ancienne version fonctionne avec.

- **Contact technique et suppléant**, renseignés par le Service Seniors dans « Régler les paramètres » → « Le
  service » (aucun nom écrit dans les documents). Ils s'affichent en haut de « Je veux… » ; tant que le contact n'est
  pas renseigné, un rappel s'y affiche pour les administrateurs seulement.
- **Fiche « correctif urgent de Django sans l'auteur »** (`docs/exploitation/correctif-urgent-django.md`, annexe 3 de la
  procédure d'exploitation) : borne dans `requirements.in`, `pip-compile` avec `--upgrade-package`, tests, `ruff`,
  `pip-audit`, `build_release.sh`, partie A. Déroulée sur une copie jetable (recalcul des empreintes, 687 tests, style et
  construction du kit réussis ; rien envoyé, version de Django du dépôt inchangée).
- **Procédure d'exploitation, section 9** : une colonne « Décision par défaut (la DSI, seule) » pour chaque cas, par
  exemple `rollback.sh --restaurer-base` ; le contact technique remplace « l'auteur » dans les consignes.
- **Convention de mise à disposition** : article 7 bis, délai de réaction pour les failles de sécurité, durée « fixée
  par les signataires ».
- Messages de `mise-a-jour-automatique.sh` et `verifier-installation.sh` : « contact technique » à la place de
  « l'auteur » (texte seul).

## [1.6.0] — 2026-12-21

**Déclaration d'accessibilité, coordonnées du service, menu nommé sur tablette** (audit du 21 décembre 2026,
constats ACC-01, ACC-02 et DES-02). **Une migration de la base** (`core 0032`, réglages ajoutés avec leur valeur en
base) ; l'ancienne version fonctionne avec.

- **Page publique « Accessibilité »** (`/accessibilite/`, sans compte), en lien en bas de toutes les pages, publiques
  et agents : « Accessibilité : non conforme ». Déclaration selon le modèle du RGAA : état de conformité, résultats et
  contenus non accessibles, date, technologies, schéma pluriannuel et plan d'action, contact, voies de recours vers
  le Défenseur des droits. Tant qu'aucun audit n'est fait, l'état est « non conforme » ; l'administrateur le change
  après l'audit dans **« Régler les paramètres » → Déclaration d'accessibilité**, avec la date, les résultats,
  l'adresse du contact accessibilité et les adresses du schéma pluriannuel et du plan d'action. Un élément non
  renseigné n'est pas affiché.
- **Pour joindre le service** : téléphone, horaires et adresse postale, réglés dans « Régler les paramètres » → Le
  service. Ils s'affichent en gros sur les pages publiques (lien personnel d'annulation, « Vos données
  personnelles », « Accessibilité », lien de pointage), le téléphone en lien direct pour appeler, et en bas de tous
  les e-mails aux participants. Nouveau repère `{telephone_service}` dans les textes des e-mails. Rien n'est affiché
  tant que ce n'est pas renseigné.
- **Menu sur tablette en hauteur ou avec un zoom fort** : les libellés du menu et de « Quitter » sont cachés à
  l'écran mais restent lus par le lecteur d'écran ; chaque lien a aussi une infobulle. Le lien du compte s'appelle
  « Mon compte (Prénom Nom) ». Contrôle de bout en bout avec axe à 800 px : `e2e/menu_tablette.js`.
- Guide de l'administrateur : coordonnées du service et déclaration d'accessibilité. Procédures et procédure
  d'exploitation : version 1.6.0.

## [1.5.2] — 2026-12-21

**E-mails aux collègues par la file d'envoi, limites par adresse** (audit du 21 décembre 2026, constats SRV-01,
COD-01, PUB-03 et SRV-08). Une messagerie lente pouvait bloquer le site, et la durée de réponse de « Mot de passe
oublié » révélait si une adresse avait un compte. **Une petite migration de la base** (`core 0031` : une colonne
facultative, une petite table, un choix ajouté) ; l'ancienne version fonctionne avec (`rollback.sh` retire alors de
la file les e-mails aux collègues qu'elle ne saurait pas envoyer).

- **Aucun e-mail ne part plus pendant une requête.** « Mot de passe oublié », l'invitation d'un collègue, « Renvoyer
  le lien d'accès », l'accès par l'annuaire ou Microsoft et l'avis aux comptes « Données personnelles » d'une demande
  d'une personne sur ses données passent par la file d'envoi, comme les e-mails aux participants : ils partent dans la
  minute (minuterie `seniors-emails`), avec les nouvelles tentatives, et apparaissent dans « Suivre les e-mails
  envoyés », seulement pour qui règle les comptes (avis RGPD : pour qui a « Données personnelles ») ; ils ne s'y
  renvoient pas (« Renvoyer le lien d'accès » sur la fiche du collègue). Un échec définitif est noté au journal.
- **Le lien pour choisir son mot de passe n'est jamais enregistré** : la file garde le texte avec « [lien personnel,
  masqué] », le lien est fabriqué au moment de l'envoi, et l'e-mail ne part pas si le compte a changé entre-temps
  (désactivé, autre adresse, autre mode de connexion). Rien du lien en base, à l'écran de suivi ou au journal ; il
  n'est plus écrit non plus dans les journaux de nginx (emplacement `/connexion/mot-de-passe/` sans journal) ni dans
  ceux de l'application (masqué, comme les liens d'annulation).
- **« Mot de passe oublié »** : la page ne cherche plus le compte ; elle enregistre l'empreinte de l'adresse tapée, et
  la minuterie d'envoi fait le reste : même page, mêmes requêtes en base, donc même temps de réponse, que l'adresse
  soit celle d'un compte ou non. Au plus un lien par compte toutes les 15 minutes et trois par heure ; dix demandes
  par adresse IP en 15 minutes (toutes comptées ; réseau /64 en IPv6). La page le dit : « Un nouvel e-mail ne peut être demandé qu'un quart d'heure plus tard ».
- Délai d'attente de la messagerie : 5 secondes par essai (20 auparavant).
- Création d'un compte et « Renvoyer le lien d'accès » : l'écran dit que l'e-mail part dans la minute, et prévient si la
  messagerie ne répond pas en ce moment.
- **nginx limite chaque adresse IP sur tout le site** : 10 pages par seconde (rafale de 20) et 20 connexions
  simultanées, réponse « 429 Trop de requêtes » au-delà ; les limites plus strictes de `/connexion/`, `/annuler/` et
  `/pointage/` ne changent pas. Valeurs réglables dans `/etc/seniors/seniors.env` (`SENIORS_NGINX_REQUETES`,
  `SENIORS_NGINX_CONNEXIONS`). **La mise à jour (`upgrade.sh`) les ajoute au site nginx en place** (seules ces lignes
  changent, avec l'emplacement du lien de mot de passe hors journal ; ancien site gardé à côté, remis si nginx le
  refuse ; un site modifié à la main où une protection ne trouve pas sa place reste tel quel, avec un avertissement) ;
  l'installation et `regler-ouverture.sh` les écrivent aussi. `verifier-installation.sh` le contrôle.
- Pour les prochains e-mails aux collègues : `core/services/emails_agents.py` (déclarer le genre d'e-mail, puis
  `mettre_en_file`).
- Procédures et procédure d'exploitation : version 1.5.2.

## [1.5.1] — 2026-12-21

**Motifs en texte libre et texte « Vos données personnelles »** (audit du 21 décembre 2026, constats RGP-01 et
DES-03). **Une migration de données** (`core 0030`, sans retour : les motifs effacés ne reviennent pas) ; l'ancienne
version fonctionne avec.

- **Motif d'un retrait** : montré sur la fiche seulement aux comptes qui voient le téléphone et l'e-mail de la
  personne. Un animateur sans accès aux coordonnées voit « Retiré(e) », sans le motif. Toujours effacé à
  l'anonymisation de la fiche.
- **Rappel sous les champs « Motif »** (retrait d'une inscription, annulation d'une séance) : « Ne notez jamais de
  raison médicale ». Le champ reste un texte libre. Le rappel est lu par les lecteurs d'écran avec le champ (toutes
  les aides sous les champs le sont maintenant).
- **Motif d'annulation d'une séance** : effacé quand la séance perd les noms des personnes (durée de conservation).
  La migration l'efface aussi des séances déjà traitées.
- **Texte « Vos données personnelles »** : réglé par le délégué à la protection des données lui-même (profil DPO,
  droit « Données personnelles ») ou par l'administrateur, « Je veux… » → « Modifier le texte « Vos données
  personnelles » ». Il n'est plus dans « Régler les paramètres », qui n'enregistre plus que ses propres réglages.
  L'écran rappelle ce que la page « Mes données personnelles » annonce à chaque personne, pour que les deux pages
  disent la même chose. Le texte lui-même n'est pas changé. Chaque modification est notée au journal.
- Guides de l'agent et de l'administrateur, procédures et procédure d'exploitation : version 1.5.1.

## [1.5.0] — 2026-12-21

**Rappel du renouvellement de fin d'année** (audit du 21 décembre 2026, constat UTI-01). Un oubli désactivait toutes
les fiches au 1er janvier sans avertissement. **Une migration de la base** (`core 0029`, quatre réglages ajoutés avec
leur valeur en base) ; l'ancienne version fonctionne avec. La bascule du 1er janvier elle-même ne change pas.

- **Bandeau** sur l'Accueil et sur « Je veux… », de l'ouverture du renouvellement au 31 décembre, pour qui peut
  préparer le renouvellement : « Renouvellement : N fiches à traiter avant le 1er janvier », avec un lien vers
  « Préparer le renouvellement de fin d'année ». Même décompte que la bascule (fiches actives sans adhésion de
  l'année suivante).
- **E-mail de rappel**, une seule fois par an, mis dans la file d'envoi par les tâches de la nuit (jamais pendant une
  requête) à la date réglée, rattrapé si le serveur était arrêté ce jour-là (jusqu'au 31 décembre). Rien ne part s'il
  ne reste aucune fiche. Noté au journal ; visible dans « Suivre les e-mails envoyés ».
- **Réglable dans « Régler les paramètres »** : date du rappel (par défaut le 20 décembre, jamais avant l'ouverture du
  renouvellement) et destinataires (collègues qui peuvent préparer le renouvellement, adresse générique du service,
  les deux, ou personne).
- Guide de l'administrateur : renouvellement et réactivation corrigés (le bouton « Réactiver la fiche » n'existe que
  si le réglage est coché ; les inscriptions annulées au 1er janvier ne reviennent pas). Guide de l'agent : le
  renouvellement. Procédures et procédure d'exploitation : version 1.5.0.
- Dossier de projet en Word, selon la charte DSI, dans `docs/projet/` : conception fonctionnelle, architecture
  technique (DAT), guide développeur, guide utilisateur, dossier RGPD et fiche sauvegarde et restauration
  (`PRJ-RESSE_*_v1.0.docx`). `scripts/build_release.sh` les remet dans `documentation/` du kit et les cite dans
  `LISEZMOI.txt` ; ils restent hors de l'archive d'installation. Aucun changement de l'application.

## [1.4.3] — 2026-12-18

**Le profil « Agent » n'a plus « Données personnelles »** (choix du propriétaire), pour garder les règles du
conservatoire : un agent gère les comptes de ses collègues en autonomie, mais ne crée ni ne règle un compte
administrateur ou DPO. **Une migration de données, réversible** (`core 0028`).

- Profil « Agent » : tout sauf « Données personnelles » ; nouvelle description (si elle n'avait pas été changée).
  Un agent n'est donc plus administrateur au sens de la 1.4.2 : il ne voit plus « Répondre à une demande sur les
  données personnelles » et ne reçoit plus les e-mails des demandes.
- Comptes « Agent » non ajustés qui avaient tous les droits : « Données personnelles » retiré, seulement s'il reste
  un autre compte actif avec tous les droits (l'administrateur). Sinon, ils gardent leurs droits (affichés
  « ajustés ») pour que quelqu'un puisse encore créer un compte DPO.
- Procédures, guides et procédure d'exploitation (Word) : version 1.4.3.

## [1.4.2] — 2026-12-18

**Profil DPO et demandes des personnes sur leurs données**, comme dans l'outil du conservatoire (kit-RESCO 1.4.2).
Numérotée 1.4.2 pour garder les deux kits au même numéro. **Une migration de la base, réversible** (`core 0027`) ;
l'ancienne version fonctionne avec (retour du code par `deploy/rollback.sh`).

- **Profil « DPO »** (délégué à la protection des données), ajouté aux profils de départ s'il n'existe pas déjà :
  seulement « Données personnelles » ; ni séances, ni fiches, ni coordonnées, ni pointage, ni statistiques, ni
  journal, ni comptes. Un profil sans séance ni fiche mais avec une partie de l'administration arrive directement
  sur l'administration ; le menu ne propose qu'elle (`Droits.seulement_administration`). Les absences répétées ne
  sont plus montrées à un tel profil.
- **Qui règle qui** (`core/permissions.py`, revérifié dans `core/services/comptes.py`) : l'administrateur (tous les
  droits au plus haut) règle tout. Une autre personne qui gère les comptes voit tous les comptes, mais ne règle que
  ceux qui n'ont aucun droit de plus que les siens, jamais le sien, ni un compte administrateur ou DPO ; elle ne
  donne jamais un droit qu'elle n'a pas, ni « Données personnelles » ; elle ne modifie ni ne supprime les profils
  « Administrateur » et « DPO ». Seul l'administrateur crée les comptes DPO. Mention « Administrateur seulement »
  dans la liste des collègues. Il reste toujours au moins un administrateur actif. Un compte DPO n'est jamais proposé
  comme animateur d'une activité (il verrait des séances et des fiches).
- **Demandes des personnes** depuis le lien personnel de leurs e-mails (`/annuler/<lien>/mes-donnees/`) : copie,
  correction (précision obligatoire) ou effacement ; aussi pour une fiche désactivée et quand l'annulation par lien
  est désactivée. Une demande du même type en attente n'est enregistrée qu'une
  fois ; cinq demandes par heure et par fiche. E-mail sans nom ni coordonnée aux comptes qui ont « Données
  personnelles ». Dans l'administration : « Demandes reçues à traiter » (date limite d'un mois, « En retard »),
  encadré sur la page « Données personnelles » de la fiche, « Marquer comme traitée » demande par demande ; l'export traite une demande
  de copie ; l'anonymisation supprime les demandes ; précisions effacées au traitement ; demandes comprises dans
  l'export et dans la durée de conservation (une demande en attente, et sa fiche, sont gardées jusqu'au
  traitement). Journal : demande reçue, demandes traitées.
- Page « Vos données personnelles » : partie « Pour exercer vos droits » (le lien personnel) toujours ajoutée.
- Guides, registre RGPD, procédures et procédure d'exploitation (Word) : version 1.4.2.

## [1.3.0] — 2026-12-18

**Mise à jour du serveur en deux scripts séparés**, comme pour le conservatoire (kit-RESCO 1.3.0) : l'application
seule, ou le système seul. Application inchangée par ailleurs ; aucune migration de la base.

- **Kit** : `Seniors-mise-a-jour-automatique-<version>.sh`, qui mettait à jour l'application puis Debian à la suite,
  est remplacé par deux scripts indépendants, rangés dans `serveur/` du kit : `Seniors-mise-a-jour-application-<version>.sh`
  (l'application seule, `deploy/upgrade.sh --oui` ; Debian n'est pas touché, le serveur n'est jamais redémarré) et
  `Seniors-mise-a-jour-systeme-<version>.sh` (logiciels de Debian seuls, `scripts/mettre-a-jour-systeme.sh --oui` ;
  redémarrage si Debian le demande, sauf `--sans-redemarrage`). On ne pousse plus une mise à jour du système pas encore
  éprouvée en même temps que celle de l'application. Les deux viennent du même modèle,
  `scripts/mise-a-jour-automatique.sh` (`@PARTIE@`) ; l'option `--sans-debian` n'existe plus. `SHA256SUMS` du kit :
  cinq lignes.
- Procédure d'exploitation (Word, partie 1 / A), procédures et guides : étapes A5 (application) et A6 (système)
  séparées.

## [1.2.0] — 2026-12-17

**« Voir comme un collègue ou un profil »**, demandé pour régler les profils au mieux (comme dans GLPI), avec les
mêmes règles que dans l'outil du conservatoire. Aucune migration de la base : mise à jour avec `deploy/upgrade.sh`,
retour arrière avec `deploy/rollback.sh`.

- **Aperçu en lecture seule** (`core/voir_comme.py`) : la personne qui gère les comptes voit l'application avec les
  droits d'un collègue (bouton « Voir comme » sur sa fiche) ou d'un profil préréglé (page « Qui peut faire quoi ? »,
  agent transitoire jamais enregistré, sans exception par secteur ni activité animée). Refusé pour soi-même, pour un
  compte désactivé, pour un compte ou un profil qui gère lui-même les comptes, et pour une cible qui a un droit que
  l'agent réel n'a pas (le message dit lequel).
- **Bandeau** en haut de chaque page : « Aperçu : vous voyez l’outil comme … (…). Lecture seule : rien ne peut être
  modifié. », avec « Revenir à mon compte ». Fin aussi à la déconnexion, au bout de 30 minutes, et dès que la cible
  ou l'agent réel ne remplit plus les conditions.
- **Rien ne peut être modifié** : formulaires refusés (page « Aperçu en lecture seule »), exports et téléchargements,
  pointage hors connexion et « Mon compte » indisponibles, et toute écriture en base refusée pendant la requête (sauf
  le journal ; garde-fou en liste blanche : seules les lectures passent). L'ouverture d'un pointage n'est pas notée,
  et les choix en cours sur l'écran de pointage ne sont pas gardés dans l'onglet. À la fin de l'aperçu, le jeton
  anti-falsification des formulaires est renouvelé ; la fin est notée au journal à toute déconnexion.
- **Coordonnées des participants** : affichées seulement si la cible et l'agent réel ont le droit de les voir.
- **Journal** : début et fin de chaque aperçu, au nom de l'agent réel ; ce qui serait noté pendant l'aperçu lui est
  attribué, avec la mention de l'aperçu, jamais à la cible.
- Guide de l'administrateur : partie « Voir comme un collègue ou un profil ».
- **Numérotée 1.2.0, comme le kit du conservatoire** (le kit 1.1.0 préparé le même jour n'est pas à installer).
  Une ancienne version d'essai portait déjà ce numéro (1.0.0-rc3) : la mise à jour compare maintenant le **code**
  et pas seulement le numéro. Une version en service au même numéro mais au code différent est remplacée (installée
  à côté dans `releases/1.2.0-<empreinte>`), jamais prise pour la nouvelle.

## [1.0.0] — 2026-12-17

**Version stable, base de référence.** Les versions d'essai numérotées 1.0.0, 1.1.0 et 1.2.0 (ci-dessous, rc1 à rc3)
sont regroupées ici ; la numérotation repart de 1.0.0, comme pour Rendevo (le site du conservatoire).

- **Kit identique à celui du conservatoire** : `kit-seniors-1.0.0.zip`, rangé en deux parties, `serveur/` (archive
  d'installation, mise à jour sans question, `seniors-fiche-infos.sh`, fichier de réponses, `SHA256SUMS`) et
  `documentation/` (procédure d'exploitation en Word, guides, code source).
- **Mêmes scripts que le conservatoire** : `deploy/assistant.sh` (installation complète), `deploy/regler-systeme.sh`
  (nouveau : système seul), `deploy/regler-annuaire.sh`, `deploy/regler-ouverture.sh` (certificat compris) et
  `deploy/regler-messagerie.sh` ; `seniors-fiche-infos.sh` relève la fiche des valeurs propres à Montluçon.
- **Procédure d'exploitation en Word** (`PRJ-RESSE-Procedure-Exploitation-v1.0.docx`), modifiable, sur le modèle
  validé pour le conservatoire.
- **Kit renommé `kit-RESSE-<version>.zip`** (dossier `kit-RESSE-<version>/`), comme demandé par la DSI ; procédure
  Word (groupe CN=GG_RESSE complété par la DSI), guides et scripts mis au nouveau nom.
- **Premier administrateur jamais pré-rempli** : son adresse e-mail et son nom (et l'adresse de l'essai de l'annuaire)
  ne sont plus gardés dans `/root/seniors-installation.conf` ni proposés à l'écran, même s'ils sont dans un fichier
  d'une version précédente ; ils se tapent à chaque installation. Avec `--oui`, le fichier de réponses rempli fait foi.

## [1.0.0-rc3] — 2026-12-14 (numérotée 1.2.0 pendant les essais)

**Annuaire LDAP aligné sur le conservatoire et scripts séparés après l'installation.** Aucune migration de la base :
la mise à jour depuis 1.1.0 se fait avec `deploy/upgrade.sh`, le retour en arrière avec `deploy/rollback.sh`. Pas à
pas : `docs/exploitation/procedure-mise-a-jour.md`.

- **Scripts séparés** : `deploy/install.sh` reste l'installation complète ; ensuite `deploy/annuaire.sh` (annuaire
  LDAP), `deploy/ouverture.sh` (nom public, relais de la DSI, certificat), `deploy/certificat.sh` (changer le
  certificat) et `deploy/messagerie.sh` (serveur d'envoi des e-mails). Chacun pose ses seules questions, montre un
  récapitulatif, garde une copie de ce qu'il remplace et propose de remettre l'état d'avant si son contrôle échoue.
- **Liaison LDAP sans chiffrement** (`SENIORS_LDAP_TLS=non`, adresses `ldap://`, port 389), seulement sur décision
  de la DSI, comme pour le conservatoire : `tester_annuaire` l'affiche en avertissement. Vide (par défaut), seul
  `ldaps://` est accepté, comme avant.
- **Adresse du contrôleur dans `/etc/hosts`** : l'adresse IP du serveur d'annuaire (et du secours) peut être donnée ;
  la ligne est marquée « Activités Seniors » et seule elle est modifiée ou retirée.
- **Mêmes informations que le conservatoire** : `deploy/annuaire.sh --depuis-conservatoire` reprend les réglages
  `RESCO_LDAP_*` de Rendevo, sauf le groupe des agents autorisés (propre au service senior, demandé) (même serveur, ou fichier exporté par `scripts/exporter-annuaire-conservatoire.sh` sur le
  serveur du conservatoire, à supprimer après usage), serveur de secours compris. `deploy/desinstaller.sh` retire les
  lignes « Activités Seniors » de `/etc/hosts`.
- **Un seul kit, comme pour le conservatoire** : `scripts/build_release.sh` fabrique `kit-seniors-<version>.zip`, à
  copier dans `/root` du serveur et à décompresser dans `/root/kit-seniors-<version>` (rien ailleurs). Il contient
  l'archive d'installation, le **code source complet** (`seniors-<version>-source.tar.gz`), `SHA256SUMS` (les deux
  archives), la **mise à jour sans question** `Seniors-mise-a-jour-automatique-<version>.sh` (empreinte de l'archive
  écrite dedans ; application puis Debian, redémarrage seulement si un nouveau noyau le demande), la **procédure
  d'exploitation** en Word, modifiable, à la charte de la DSI (`DSI_Procedure-Exploitation-Seniors_v<X.Y>.docx`,
  source `docs/exploitation/dossier-exploitation.md`, fabriquée par `scripts/fabriquer-procedure-word.sh`), les guides en texte,
  `verifier-installation.sh`, `tester-email.sh`, `collecter-infos.sh`, le fichier de réponses `reponses-modele.conf`
  (`deploy/install.sh --modele`, rempli pour `seniors.montlucon.fr`) et `LISEZMOI.txt`.
- **Une seule page de connexion** pour les comptes de l'annuaire et les comptes de l'application (déjà le cas, rappelé
  dans la procédure) : le mode de connexion de chaque compte, choisi par l'administrateur, dit quel mot de passe est
  vérifié.
- **`scripts/collecter-infos.sh`** : relevé en lecture seule de l'état d'un serveur (versions, réglages sans les
  secrets, site, ouverture, annuaire, messagerie) à transmettre pour préparer une intervention.

## [1.0.0-rc2] — 2026-12-10 (numérotée 1.1.0 pendant les essais)

**Durée de conservation des données des participants et page « Vos données personnelles »**, demandées par le
délégué à la protection des données. La base change peu (migration 0026 : nombres gardés d'une séance sans les noms,
durée de conservation des participants, texte « Vos données personnelles » ; l'ancienne colonne de durée des fiches
désactivées reste dans la base sans être utilisée) ; l'ancienne version fonctionne avec, le retour du code suffit.
Mise à jour pas à pas : `docs/exploitation/procedure-mise-a-jour.md`.

- **Conservation 24 mois** (DUA 841/16, services aux personnes âgées, repas et animations diverses) : chaque nuit
  (tâche de 0 h 20), une séance de plus de 24 mois perd les noms des personnes et ne garde que ses nombres
  d'inscrits, de présents et d'absents (inscriptions, pointages, corrections, e-mails, demandes de contact et envois
  hors connexion supprimés ; lignes du journal sans nom de personne) ; une fiche sans inscription, présence, série,
  adhésion ni modification depuis 24 mois est supprimée ; les adhésions, e-mails et demandes de contact de plus de
  24 mois aussi. Une ligne au journal (catégorie RGPD) résume chaque passage. Durée réglable (1 à 120 mois) dans
  « Régler les paramètres », carte **Données personnelles (RGPD)**, qui annonce ce qui sera effacé la nuit suivante ;
  baisser la durée affiche un avertissement. Le réglage « fiches désactivées » disparaît (remplacé par celui-ci) ; la
  durée du journal reste facultative.
- **Séance sans les noms** : la page de la séance montre ses nombres (« Durée de conservation passée ») au lieu des
  listes ; elle ne se pointe plus (en ligne, sur place ou hors connexion). Les statistiques gardent les nombres ;
  seul le nombre de personnes différentes ne compte plus ces séances, ce que la page et l'export disent.
- **Page « Vos données personnelles »** (`/vos-donnees/`, publique) : le texte d'information du délégué à la
  protection des données, modifiable dans la même carte des paramètres, à imprimer pour la remettre à l'adhésion. Un
  lien vers elle est ajouté en bas de chaque e-mail aux participants (et des copies au service) et de la page
  d'annulation.
- **Commande `purger_donnees --essai`** : dit ce qui serait effacé, sans rien modifier ; `deploy/upgrade.sh` l'affiche
  en fin de mise à jour.

## [1.0.0-rc1] — 2026-12-08 (numérotée 1.0.0 pendant les essais)

**Première version de production.** Correctifs de sécurité, publication derrière le relais de la DSI (Nginx Proxy
Manager) et annuaire de la collectivité réglé par l'installation. La base change peu (migration 0022 : description d'un rôle ; 0023 : le nom d'un lieu n'est plus unique
pour tout le service ; 0024 : double authentification réglable par profil, valeur gardée dans la base ; 0025 : deux
tables pour les e-mails créés par l'administration) ; l'ancienne version fonctionne avec, le retour du code suffit.
Sans relais, l'installation reste celle d'avant. Mise à jour pas à pas :
`docs/exploitation/procedure-mise-a-jour.md`.

- **Écrans présentables** : le pied de page n'affiche plus que « Usage interne · Activités Seniors <version> » et la
  collectivité (plus de nom de personne : réglage `SENIORS_AUTHOR_NAME` supprimé ; dans `/etc/seniors/seniors.env`,
  `deploy/install.sh` et `deploy/upgrade.sh` le laissent vide, pour qu'une version antérieure remise en service
  n'affiche pas non plus de nom) ; page de connexion sans la phrase
  « Réservé aux agents du Service Seniors » ; plus aucune note de travail dans l'application : la carte des paramètres
  s'appelle « Liste d'attente, fiches et renouvellement », les aides disent seulement le réglage par défaut. Le nom
  de l'auteur est remplacé dans la licence et la convention par le champ à remplir `[NOM DE L'AUTEUR]`.
- **Lieux propres à chaque site** : deux sites peuvent avoir chacun un lieu du même nom (« Salle 1 » de la Maison
  des Aînés et « Salle 1 » de l'Université du Temps de Vivre) ; ce sont deux lieux distincts, une séance dans l'un
  n'occupe pas l'autre. Le nom reste unique dans chaque site (majuscules et minuscules confondues, lieux désactivés
  compris). Un lieu partagé (plusieurs sites cochés) reste un seul lieu pour tous ses sites. En enregistrant un lieu
  dont le nom existe dans un autre site, un message rappelle que ce sont deux lieux et comment les réunir s'il
  s'agit de la même salle. Dans les listes de choix, deux lieux du même nom sont suivis de leur site. Les messages
  à l'écran restent le temps d'être lus (4,5 secondes pour un message court, plus pour un long).
- **E-mails créés par l'administration** : dans « Choisir les e-mails envoyés aux participants », le bouton « Créer
  un e-mail » ajoute des e-mails aux cinq prévus : à l'inscription (un seul pour une inscription chaque semaine, y
  compris le passage depuis la liste d'attente), de 1 à 168 heures ou de 1 à 60 jours avant la séance, ou le même délai
  après la séance aux inscrits, aux présents ou aux absents (d'après le pointage, attendu au plus 7 jours) ; pour
  toutes les activités, celles de certains sites ou certaines activités ; texte avec les repères habituels (un repère
  mal écrit est signalé), aperçu, copie au service, suspension, suppression. Un e-mail ne part jamais deux fois pour
  une même personne et une même séance, ni pour les séances passées avant sa création ; il est refait si la séance
  change avant son départ. Nom de l'e-mail dans le suivi des e-mails ; création, réglages et suppression au journal.
  Le journal d'un e-mail abandonné donne son nom (« Rappel avant la séance ») au lieu de son code.
- **Double authentification réglable par profil** : obligatoire pour tous les profils, comme avant. Une case de la
  fiche du profil la rend facultative, seulement pour un profil limité au pointage (ni fiches, ni téléphone ni e-mail
  des participants, « Voir seulement » sur les séances, ni statistiques ni administration) : la personne se connecte
  avec son mot de passe seul, y compris avec un compte Microsoft. Le réglage vaut tout de suite pour les comptes du
  profil et se vérifie à chaque page avec les droits réels du compte : s'ils s'élargissent, la session se ferme et le
  code est demandé à la connexion suivante. Connexion sans code notée au journal ; « Mon compte », la fiche du
  collègue et « Qui peut faire quoi ? » l'indiquent. Aucun autre compte n'y échappe.
- **Annuaire de la collectivité dans l'installation** : `deploy/install.sh` pose, comme pour la messagerie, les
  questions de la connexion par l'annuaire (facultative, Entrée = aucune) : serveur et serveur de secours (une adresse
  IP est expliquée puis redemandée : le certificat porte le nom du serveur), port, certificat de l'autorité (`.cer` de
  Windows ou `.pem`, recopié dans `/etc/seniors/annuaire-ca.pem`), compte de service et son mot de passe (saisie
  masquée, écrit seulement dans `/etc/seniors/seniors.env`), endroit où chercher (proposé d'après le domaine), groupe
  des agents autorisés (groupes imbriqués compris, comptes Windows désactivés toujours exclus), champ de l'adresse
  e-mail, adresse pour l'essai. Récapitulatif sans mot de passe ; à l'étape 8, essai de connexion avec correction et
  nouvel essai en cas d'échec. Nouvelle option `--annuaire` pour brancher, corriger ou couper l'annuaire d'une
  installation existante (réglages d'avant remis si l'essai échoue et qu'on le demande ; `--oui` avec
  `SENIORS_LDAP_BIND_PASSWORD`). Réponses gardées sans mot de passe (`LDAP_…` dans `/root/seniors-installation.conf` ;
  les anciennes lignes `SENIORS_LDAP_…` y sont reprises) ; la désinstallation garde une copie du certificat de
  l'autorité (`/root/seniors-annuaire-ca.pem`).
- **Contrôle pas à pas de l'annuaire** : nouvelle commande `seniors-manage tester_annuaire [adresse]` (connexion
  chiffrée et certificat de chaque serveur, compte de service, endroit où chercher, groupe, nombre de comptes
  rattachables, adresse d'un agent), chaque échec expliqué avec un conseil, aucun mot de passe affiché ; utilisée par
  l'installation et par `verifier-installation.sh` quand l'annuaire est réglé.
- **Serveur de secours pour l'annuaire** : `SENIORS_LDAP_URI` accepte plusieurs serveurs séparés par des espaces ; le
  suivant sert seulement quand le précédent ne répond pas (réseau, certificat), jamais pour refaire un essai refusé.
  Le nom affiché d'un agent est lu tel que l'annuaire l'envoie (accents compris).
- **Documentation sans notes de travail** : les questions posées pendant la construction sont retirées des documents et
  du code. Les choix retenus, réglages d'origine compris, sont décrits simplement dans `docs/exigences.md`,
  section 5 « Fonctionnement retenu ».
- **Procédures** : contrôle du certificat du relais (commande `curl` sur `/sante`, date de fin avec `openssl`)
  dans les étapes de vérification.

- **Django 5.2.20** (au lieu de 5.2.19) : dernière version corrective de la série 5.2 LTS, publiée le 2 décembre 2026
  (les correctifs de sécurité de Django passent par ces versions). `pip-audit` : aucune faille connue dans les
  bibliothèques livrées. Fichiers de licence de la roue
  inchangés (`THIRD-PARTY-NOTICES.md`).
- **Correctifs de sécurité du serveur** : nouvelle commande `seniors-mise-a-jour-systeme`
  (`scripts/mettre-a-jour-systeme.sh`, installée par `deploy/install.sh` et `deploy/upgrade.sh`, retirée par la
  désinstallation). Elle met à jour tout ce qui n'est pas l'application (Debian, nginx, PostgreSQL, OpenSSL, Python,
  noyau) : liste des mises à jour (« * » : correctif de sécurité) et confirmation, copie de sécurité de la base,
  installation (fichiers de réglages modifiés sur le serveur gardés, rien n'est retiré), correctifs automatiques
  chaque matin (`unattended-upgrades`) avec redémarrage des services qui utilisaient une bibliothèque corrigée
  (`needrestart`), contrôle de l'application, avis quand un nouveau noyau demande un redémarrage du serveur. Réglages
  dans des fichiers à part (`/etc/apt/apt.conf.d/52seniors-mises-a-jour-auto`, `/etc/needrestart/conf.d/seniors.conf`) ;
  signale un réglage de la DSI qui couperait les correctifs automatiques ; `--sans-automatique` si la DSI applique ses
  propres règles. La désinstallation garde ces correctifs automatiques (ils protègent le serveur).
- **Vérification** (`verifier-installation.sh`) : nouveau contrôle « Correctifs de sécurité de Debian automatiques »,
  nombre de mises à jour Debian en attente, avis de redémarrage pour un nouveau noyau ; derrière le relais, signale
  (« À VOIR ») une adresse de relais sans doute mal déclarée : presque toutes les visites viennent d'une même adresse
  interne non déclarée (les adresses publiques des visiteurs ne sont jamais écrites dans le rapport).
- Fin de l'installation : rappel de lancer `seniors-mise-a-jour-systeme`.
- **Relais de la DSI** : les informations pour la personne qui gère le relais indiquent aussi « Access List :
  Publicly Accessible » et les cases à laisser décochées (« Cache Assets », « Websockets Support »).
- **Mode « derrière le relais de la DSI »**, désactivé par défaut : quand le relais Nginx Proxy Manager de la DSI
  détient le certificat HTTPS et transmet les visites en HTTP, `deploy/install.sh` le prend en charge avec l'option
  `--frontal IP[,IP…]` ou la nouvelle question « Adresse IP du relais de la DSI placé devant ce serveur (Entrée =
  aucun) » (réponse gardée dans `/root/seniors-installation.conf`, ligne `RELAIS=`, et affichée au récapitulatif).
  Avec un relais : pas d'étape certificat (« certificat géré par le relais »), site nginx
  `deploy/nginx/seniors-frontal.conf` (HTTP seulement, mêmes emplacements, limitations et journaux que
  `seniors.conf`, adresse réelle du visiteur crue seulement venant du relais, `X-Forwarded-Proto` forcé à `https`),
  contrôle final en HTTP sur `127.0.0.1` avec le nom du site. Changer d'adresse ou revenir sans relais : relancer
  l'installation, le site nginx est remplacé et l'ancien gardé (`seniors.ancien-<date>`).
- **Informations pour le relais** : à la fin de l'installation, et à tout moment avec la nouvelle commande
  `seniors-infos-relais` (`scripts/infos-relais.sh`, installée aussi par `deploy/upgrade.sh`) : nom du site, adresse
  IPv4 interne du serveur (sans 127.0.0.1 ni adresses de Docker), protocole et port à renseigner (`http` / `80` avec
  relais, `https` / `443` sinon), réglages de Nginx Proxy Manager à cocher (et HSTS à ne pas cocher).
- **Vérification** (`scripts/verifier-installation.sh`) : reconnaît le mode relais d'après le site nginx installé ;
  contrôle alors la page en HTTP local, l'en-tête HSTS, et que les visites ne sont pas notées à l'adresse du relais
  (adresse réelle des visiteurs bien transmise), au lieu du certificat et de HTTPS.
- `--changer-certificat` derrière le relais : explique que le certificat se change dans le relais, sans rien modifier.
- Désinstallation : retire aussi `seniors-infos-relais` et les anciens sites nginx gardés ; garde l'adresse du relais
  pour la réinstallation.
- Adresse réelle des visiteurs vue par l'application (`core/security.py`) : déjà correcte derrière le relais (nginx du
  serveur reste le seul à parler à l'application) ; tests ajoutés (`core/tests/test_relais.py`).
- **Documentation** : `installation.md`, « Installation derrière le relais de la DSI (Nginx Proxy Manager) » (réglages
  de NPM : Scheme `http`, Forward Hostname / IP, Forward Port `80`, Block Common Exploits, certificat et Force SSL,
  pas de HSTS ; quatre conditions à faire confirmer) ; procédure d'installation, dépannage, mesures de sécurité.

## [0.2.2] — 2026-12-04

Désinstallation et réinstallation. Aucun changement de l'application ni de la base.

- **Désinstallation** (`deploy/desinstaller.sh`) : garde aussi l'adresse et le nom du premier administrateur (le plus
  ancien compte local actif qui gère les comptes) dans `/root/seniors-installation.conf`, et la réinstallation les
  propose. Seul le mot de passe de la messagerie reste à taper.
- **Documentation** : procédure courte « Tout effacer et réinstaller » (`docs/exploitation/repartir-de-zero.md`) :
  pour chaque étape, la commande, le résultat attendu et quoi faire en cas de problème ; valeurs à contrôler pour chaque
  question de l'installation. Rejouée à la lettre sur un serveur de test configuré comme celui de la collectivité.

## [0.2.1] — 2026-12-03

Installation et désinstallation. Aucun changement de l'application ni de la base : mise à jour depuis 0.2.0 par
`deploy/upgrade.sh` sans précaution particulière (retour arrière simple possible).

- **Installation en une fois** (`deploy/install.sh`) : toutes les questions au début, sans rien modifier (nom du site,
  collectivité, certificat, messagerie avec mot de passe masqué, premier administrateur), récapitulatif à corriger ou
  valider, puis 9 étapes sans question : `seniors.env` complet, certificat posé (fichiers de la DSI contrôlés : `.pfx`,
  `.cer` Windows, clé séparée, chaîne remise dans l'ordre ; ou certificat de test), contrôle HTTPS, e-mail de test
  (correction et nouvel essai s'il est refusé), premier administrateur, vérification complète. Réponses sans secret
  gardées dans `/root/seniors-installation.conf` et proposées au lancement suivant ; mode `--oui` avec fichier de
  réponses ; `--changer-certificat` pour remplacer seulement le certificat. Serveur sans IPv6 pris en charge (nginx).
- **Désinstallation complète** (`deploy/desinstaller.sh`) : services, base et rôle PostgreSQL, application,
  configuration et clés, sauvegardes, site nginx et ses journaux, utilisateur système ; confirmation en tapant le nom
  du site ; certificat et réglages sans secret gardés pour réinstaller ; contrôle final
  (`docs/exploitation/desinstallation.md`).
- Valeurs de `seniors.env` contenant une barre oblique inverse `\` (ou commençant par un guillemet ou une espace) :
  écrites entre guillemets doubles par l'installation, sinon systemd les déformait (mot de passe du relais refusé) ;
  règle documentée dans `configuration.md`.

## [0.2.0] — 2026-12-02

Retours de la première installation. **Mise à jour depuis 0.1.0** : `deploy/upgrade.sh` (voir
`docs/exploitation/procedure-mise-a-jour.md`). La base change (migrations 0019 à 0021) : pour revenir à 0.1.0, il
faut aussi restaurer la base (`deploy/rollback.sh --restaurer-base`). Configuration : rien d'obligatoire ; nginx :
ajouter facultativement `proxy_headers_hash_max_size 1024;` et `proxy_headers_hash_bucket_size 128;` (supprime un
avertissement au démarrage).

- **Formule toujours contrôlée**, y compris une fois la séance commencée : l'ajout sur place ne propose que les
  personnes dont l'adhésion de l'année comprend une formule de l'activité, et le refuse sinon ; la création rapide
  d'une fiche demande la formule (adhésion créée avec elle). Réglage « contrôler l'adhésion à l'ajout sur place »
  supprimé (migration 0019).
- **Activités** : « Modifier ou supprimer une activité » depuis le calendrier et la séance (retour à la page de
  départ) ; suppression seulement sans inscription ni pointage, sinon archivage (refusé tant qu'il reste des séances
  à venir), journalisé.
- **Animateurs** : tout compte actif peut animer une activité ; « Animée par … » sur chaque séance ; l'animateur voit
  et pointe ses séances et voit **en lecture seule** les fiches de ses inscrits (onglet « Mes inscrits »).
  Intervenants = personnes extérieures sans compte (migration 0020 : un intervenant « du service » qui a un compte
  devient animateur).
- **Salle déjà prise** au même moment par une autre activité : alerte à la création, aux séances répétées et à la
  modification ; la personne coche « Je garde cette salle » ou change de salle ou d'horaire ; l'accord est noté au
  journal et la séance affiche « Salle partagée » (RG-31).
- **Profils préréglés** : créer (en partant d'un profil existant), renommer, régler, supprimer ; les comptes d'un
  profil supprimé gardent leurs droits (« Droits personnalisés ») ; « Administrateur » protégé (DROIT-20).
- **Administration** rangée par thèmes (Équipe et accès, Activités et lieux, Participants, E-mails et réglages,
  Suivi) ; une seule entrée « Intervenants et liens de pointage ».
- **Suivi des e-mails** (RG-32) : écran « Suivre les e-mails envoyés » (partis, en attente, en échec, plus utiles ;
  cause en clair : adresse de la personne ou messagerie) ; un e-mail non remis ajoute la personne à « À contacter » ;
  « Renvoyer » un e-mail ou tous les échecs récents ; « Elle ne l'a pas reçu » ; bouton « E-mails envoyés » sur la
  fiche ; échec d'un e-mail à un collègue affiché et noté au journal (migration 0021).
- `scripts/tester-email.sh` : test de la messagerie étape par étape sur le serveur, rapport sans secret.
- Installation : `scripts/verifier-installation.sh` (Host et HTTPS simulés, sans DNS ni sudo), commande
  `lienmotdepasse`, tailles `proxy_headers_hash_*` dans `deploy/nginx/seniors.conf`.

## [0.1.0] — 2026-11-04

Première version.

### Lot 1 — Socle
- Projet Django 5.2 (Python 3.13, PostgreSQL), configuration par variables d'environnement ; production par défaut
  (refus de démarrer sans clé secrète ni clé TOTP), e-mails écrits dans `var/mail/` en développement.
- Modèle de données complet (section 6) avec identifiants non devinables.
- Comptes agents, double authentification obligatoire (TOTP, codes de secours), verrouillage progressif, limite par
  adresse IP, déconnexion après inactivité ; connexion facultative par l'annuaire (LDAP) et par le compte Microsoft
  (OpenID Connect), désactivées par défaut.
- Module unique de droits (`core/permissions.py`) : secteurs, niveaux, coordonnées, profils préréglés.
- Journal des actions sensibles, gabarit de base et charte graphique, commande `seed_demo`.

### Lot 2 — Activités et séances
- Calendrier de la semaine (5 colonnes, samedi et dimanche s'il y a des séances), semaines précédente et suivante,
  places restantes ou « Complet », jours fériés signalés (calcul local, sans service extérieur).
- Gestion d'une séance en trois onglets (Inscrits, Liste d'attente, La séance) ; modification (horaire, lieu,
  intervenant, capacité jamais sous le nombre d'inscrits) et annulation avec récapitulatif et prévenance des inscrits.
- Création d'une séance et de séances répétées (même jour, même heure, chaque semaine, jours fériés sautés au choix)
  avec récapitulatif avant confirmation.
- Administration des activités (formules autorisées, pictogramme, couleur), formules, lieux, ensembles, intervenants.
- File d'e-mails avec nouvelles tentatives (commande `envoyer_emails`), textes modifiables, copie à l'adresse du
  service, liste « À contacter » pour les personnes sans e-mail.

### Lot 3 — Participants et inscriptions
- Écran « Participants » (liste à gauche avec recherche instantanée, fiche à droite) : adhésion et formules de l'année,
  coordonnées selon les droits (sinon « Coordonnées non visibles avec votre profil »), séances à venir, présences et
  absences de la période, historique ; fiches désactivées en lecture seule ; création (signalement des homonymes),
  modification journalisée, renouvellement individuel pour l'année suivante, réactivation.
- Parcours d'inscription par l'agent : séance → « Inscrire une personne » → nom → fiche → confirmation ; case
  « Inscrire chaque semaine » avec récapitulatif (inscrit / en attente / conflit d'horaire).
- Règles RG-01 à RG-11 et RG-17 à RG-20 : adhésion et formule, capacité jamais dépassée (verrou sur la séance),
  chevauchements, liste d'attente par séance, retraits justifiés ou non (deux grands boutons, choix modifiable),
  passage automatique avec e-mail (copie au service) ou liste « À contacter ».

### Lot 4 — Accueil et pointage
- Accueil « Activités du jour » avec le bandeau des jours de la semaine, état de chaque séance (à venir, en cours,
  pointage à faire, pointage fait), grand bouton « Faire le pointage » / « Voir le pointage » (grisé « Pointage le
  jour même » pour une séance future), bandeau des personnes à contacter.
- Pointage « présent par défaut » : deux grands boutons par ligne, barre fixe avec les compteurs, confirmation
  récapitulant les absents ; ordre (inscription / alphabétique) et affichage (« Prénom Nom » / « Nom Prénom »)
  mémorisés sur l'appareil ; ajout sur place (fiche existante, s'il reste de la place) ; création rapide de fiche
  (paramètre, désactivée par défaut) ; corrections sans limite de durée, tracées (avant, après, qui, quand) ;
  avertissement si la séance est ouverte sur un autre appareil.

### Lot 5 — Absences répétées et renouvellement
- RG-21 à RG-23 : compte des absences injustifiées (pointage et retraits tardifs non justifiés), seuil et période
  paramétrables, liste simple avec « Voir le détail », inscriptions « à confirmer » (sans place réservée par défaut,
  sans e-mail) à confirmer ou refuser par un agent ; visible de tous les agents sauf le profil intervenant.
- RG-25 : écran « Préparer le renouvellement » (case à cocher par personne, récapitulatif), ouvert à partir du
  15 décembre ; renouvellement individuel depuis la fiche.
- RG-26 : bascule du 1er janvier (désactivation des fiches non renouvelées, inscriptions futures annulées, liste
  d'attente qui avance, rapport au journal), rattrapée si le serveur était arrêté, jamais le jour de l'installation.
- RG-27 : purge / anonymisation selon les durées de conservation, inactive tant qu'elles ne sont pas réglées ;
  export et anonymisation d'une fiche (droits des personnes).
- Commandes `taches_quotidiennes`, `bascule_annuelle`, `purger_donnees`.

### Lot 6 — Statistiques et export Excel
- Écran « Statistiques » : période par dates libres (raccourcis ce mois, mois dernier, cette année), filtre « les
  deux ensembles » ou chacun séparément, six chiffres présentés comme des réponses à des questions, une carte par
  activité (présents, absents, remplissage, personnes différentes, total des présences), limité aux secteurs lisibles.
- « Exporter pour Excel » : fichier .xlsx écrit avec la bibliothèque standard (onglet de synthèse et un onglet de
  détail par activité), sans formule ni macro, lisible par Excel 2019, ONLYOFFICE et LibreOffice ; export journalisé.

### Lot 7 — Administration « Je veux… »
- Page d'accueil de l'administration en tâches écrites en langage courant, affichées selon les droits.
- Ajouter un collègue (identité, mode de connexion, rôle, récapitulatif, e-mail d'accès) ; changer les droits d'une
  personne (profil préréglé à appliquer puis ajuster, niveau général, exceptions par ensemble et par activité,
  coordonnées, fonctions) avec journal avant / après et garde-fou du dernier gestionnaire des comptes ; désactiver,
  réactiver, renvoyer l'accès, réinitialiser la double authentification ; profils préréglés modifiables.
- Donner un accès « pointage seul » à un intervenant (compte relié à l'intervenant).
- Régler les paramètres ; modifier les textes des e-mails ; journal filtrable (dates, agent, type) et paginé.
- Données personnelles d'une fiche : export (droit d'accès) et anonymisation avec confirmation (droit à l'effacement).

### Lot 8 — Hors connexion du pointage et installation sur tablette
- Application installable (manifeste web, icônes, service worker) ; le service worker garde les fichiers de
  l'application et la page de pointage hors connexion, jamais de donnée de participant.
- En ligne, la tablette garde les séances du jour et les prénoms et noms des inscrits (jamais les coordonnées).
- Hors connexion : pointage et validation sur l'appareil, bandeau « Hors connexion — X pointage(s) en attente
  d'envoi », envoi automatique au retour de la connexion (identifiant d'envoi : jamais traité deux fois).
- Pointage validé entre-temps sur un autre appareil : les deux versions sont gardées (journal), l'écart est montré à
  l'agent qui choisit la version à retenir (correction tracée).
- Données de l'appareil effacées après envoi et à la déconnexion (avertissement s'il reste des envois).
- Test de bout en bout `e2e/hors_connexion.js` (Playwright).

### Lot 9 — Exploitation et documentation
- Scripts d'installation (`deploy/install.sh`), de mise à jour avec sauvegarde préalable et retour automatique
  (`deploy/upgrade.sh`), de retour arrière (`deploy/rollback.sh`, base comprise sur demande), de copie de sécurité et
  de restauration (`scripts/backup.sh`, `scripts/restore.sh`), commande `seniors-manage`, archive de livraison avec
  les bibliothèques vérifiées (`scripts/build_release.sh`).
- Services systemd durcis (application, e-mails chaque minute, tâches de la nuit, sauvegarde), configuration nginx
  (HTTPS, limitation des essais de connexion), modèle de configuration.
- Documentation : exigences (RG-xx et droits reliés aux tests), architecture, guide du développeur, exploitation,
  guides de l'agent et de l'administrateur, mesures de sécurité, registre RGPD (modèle).
- Licence d'utilisation « tous droits réservés » (`LicenseRef-ActivitesSeniors-Usage-Collectivite`), mentions des
  composants tiers, modèle de convention de mise à disposition : projets à faire relire par le service juridique.
- Intégration continue à la demande (tests, couverture ≥ 85 %, ruff, shellcheck, check --deploy, pip-audit).

### Corrections issues de la revue indépendante (avant livraison)
- Liste d'attente : elle passe avant un nouvel arrivant quand une place se libère ; elle avance aussi après un
  retrait, l'annulation ou le changement d'horaire d'une séance en conflit, un changement de formule, un
  renouvellement ou une réactivation de fiche.
- Inscriptions « à confirmer » : la place n'est réservée que si le paramètre est activé et s'il reste de la place
  (`place_reservee`) ; confirmation et ajout sur place en tiennent compte.
- Absences répétées : séances annulées, personnes finalement présentes ou réinscrites et fiches anonymisées exclues.
- Séance commencée : plus de modification ni d'annulation.
- Hors connexion : un pointage validé entre-temps sur un autre appareil devient un écart à arbitrer, pas un refus ;
  à la déconnexion, plus aucune réponse réseau tardive ne réécrit les données de l'appareil, et les noms des inscrits
  sont aussi effacés dès qu'une page s'ouvre hors session (les préférences d'affichage restent).
- Droits : ajout sur place réservé aux agents qui voient les participants ; coordonnées masquées dans le formulaire
  de fiche sans le droit correspondant ; justification d'un retrait obligatoire quand elle est demandée.
- E-mails : un e-mail abandonné après la dernière tentative est noté au journal et fait échouer la commande
  `envoyer_emails` (visible dans la supervision).
- Production : `SENIORS_ALLOWED_HOSTS` et `SENIORS_SITE_URL` obligatoires ; contrôle de santé et `collectstatic` des
  scripts passés par le fichier de configuration (chargé par systemd) ; retour arrière qui relance les minuteries ;
  restauration qui arrête les services ponctuels ; installation qui garde une configuration nginx existante.
- Pilote PostgreSQL : `psycopg` en pur Python, avec la bibliothèque `libpq5` de Debian (installée par
  `deploy/install.sh`, contrôlée à chaque installation de version) ; la roue `psycopg-binary` et ses 14 bibliothèques
  natives quittent l'archive (13 roues au lieu de 14), avec leurs obligations de licence.
- Droits lisibles : écran « Qui peut faire quoi ? » (droits réels de chaque profil), tâche « Voir qui peut faire quoi
  selon le profil », résumé des droits de chaque collègue avec la mention « ajusté », rôle expliqué à l'ajout d'un
  collègue. Profil Gestionnaire conforme au repère validé en réunion.
- Audit de conformité au cahier des charges (61 écarts examinés, 31 confirmés et corrigés ou listés) : titre
  « Activités du jour » et bandeau des jours avec le week-end quand il y a des séances ; « Modifier » et « Annuler la
  séance » visibles dès l'ouverture d'une séance ; intervenant retirable ; formules obligatoires ; activités suivies
  et 3 prochaines séances sur la fiche ; tâche « Données personnelles » ; anonymisation des motifs de retrait et
  export complété ; noms d'onglets Excel ; même pointage validé sur deux appareils (écart montré) ; réactivation
  d'une fiche, date du renouvellement, place en liste d'attente et contrôle de l'ajout sur place réglables.
- Aperçu navigable pour relire l'application sans serveur (`outils/apercu/fabriquer.sh`, hors archive de livraison).
- Archive de livraison : tous les tests, dont le test de bout en bout `e2e/` ; licence d'utilisation (version 1.1),
  convention de mise à disposition et mentions des composants tiers jointes.
- Textes et écrans : accords singulier / pluriel, années affichées, bandeau des jours sur 7 jours le week-end,
  séances passées lisibles ; licence, mentions tierces et convention mises en cohérence.

### E-mails de confirmation et de rappel, page de connexion en accueil (avant livraison)
- E-mail de **confirmation d'inscription** (un seul pour « Inscrire chaque semaine », séances en liste d'attente
  citées ; aussi à la confirmation d'une inscription « à confirmer ») et **rappel avant chaque séance** (24 h avant
  par défaut, une seule fois, refait si l'horaire change), préparé chaque minute par `envoyer_emails`.
- **Lien personnel d'annulation** dans ces e-mails : sans compte, la personne voit ses séances à venir et annule sa
  venue ou quitte une liste d'attente, après confirmation ; la place libérée va à la liste d'attente. Une annulation
  après le délai de retrait est « à qualifier » par un agent (accueil, page « Absences répétées », fiche) ; réglable.
  Jeton de 256 bits par fiche, essais limités, absent des journaux, effacé à l'anonymisation, révocable
  depuis l'écran des données personnelles.
- Administration → **« Choisir les e-mails envoyés aux participants et leur texte »** : chaque e-mail envoyé ou non,
  copie au service ou non, délai du rappel, texte (repères `{seances}` et `{annulation}` en plus) ; réglage du lien
  d'annulation ; envois des 30 derniers jours. Un e-mail d'information désactivé ajoute la personne à « À contacter ».
- La **page d'accueil du site est la connexion** (`/`) ; mention « pas de compte : demandez-le à un administrateur »
  (aucune inscription seul ; premier compte par `createadmin`).
- Aperçu navigable : départ sur la page de connexion, profil « participante » (exemples d'e-mails, page
  d'annulation), horloge figée au jeudi de la semaine.
- Relecture indépendante de ces ajouts : confirmation d'annulation acceptée par la protection contre la falsification
  de requête (`Referrer-Policy: strict-origin` au lieu de `no-referrer`, qui faisait refuser l'envoi) ; « / » en
  affichage seulement ; copie au service sans le lien personnel ; jeton masqué dans tous les journaux ; « 24 h
  avant » calculé en temps réel au changement d'heure ; rappels du lendemain jamais bloqués par les séances du jour ;
  jeton créé avec la fiche (plus effacé par un enregistrement concurrent) et remplacé à la révocation ; essais de
  liens faux comptés à part de la connexion ; un rappel resté en file ne part plus si la séance a commencé, est
  annulée ou si la personne s'est retirée ; une erreur des rappels n'empêche plus l'envoi des autres e-mails.
- Seconde relecture (contradictoire, quatre angles) : adresse e-mail corrigée → nouveau lien ; rappel encore en file
  refait après une modification de la séance ; copies au service repérées (ni comptées comme envois, ni « prévenir la
  personne » si elles échouent) ; objet d'e-mail toujours sur une ligne ; pages d'erreur de `/annuler/` pour la
  personne ; lien ouvert sur un navigateur où une session d'agent a expiré ; journal d'accès nginx sans l'en-tête
  Referer ; écran des données personnelles juste (lien envoyé ou non) et révocation qui met à jour les e-mails en
  file ; textes (« 1er », pluriels, liste d'attente quittée, « À contacter » quand un e-mail est désactivé) ;
  retrait tardif « sans effet » sur la fiche si la personne est réinscrite ou venue, ou si la séance est annulée ;
  hors connexion, une personne inscrite ou retirée après le chargement de la tablette est signalée (message d'envoi et
  journal : pointage à vérifier) ; pas de rappels vers les adresses fictives de la démonstration ; adresse e-mail
  corrigée : les e-mails encore en file partent à la nouvelle adresse avec le nouveau lien (adresse retirée : « À
  contacter ») ; étape de confirmation de la page d'annulation par simple adresse (retour arrière sans erreur). Installation existante : reprendre `deploy/nginx/seniors.conf` (format du journal, `/annuler/`).
- Rappel avant la séance **48 h avant** par défaut (au lieu de 24 h, migration 0012) : une annulation faite avec le
  lien du rappel dans les 24 h qui suivent reste avant le délai de retrait.

### Sites et lieux, lien de pointage des intervenants extérieurs (avant livraison)
- **Sites et lieux** : « ensemble » devient « site » à l'écran (Maison des Aînés, Université du Temps de Vivre, site
  extérieur), avec une adresse facultative ; les lieux (salle, parc…) sont rattachés à un ou plusieurs sites
  (migration 0013). Pour une activité ou une séance, seuls les lieux de son site sont proposés (filtrage immédiat à
  l'écran, contrôle par le serveur). Écran « Sites et lieux » ; droits et statistiques « par site » ; les
  participants voient « salle – site, adresse » dans leurs e-mails.
- **Intervenants extérieurs** : plus de compte « pointage seul » ni de profil « Intervenant » (migrations 0014 et
  0015 : chaque compte de ce type devient un lien à envoyer, avec son adresse et ses activités). Administration →
  Intervenants : e-mail, activités pointées, date de fin, « Envoyer le lien de pointage », « Rendre le lien
  inutilisable » (droit « comptes et droits »). Le lien (`/pointage/<jeton>/`, sans compte) ouvre seulement les
  séances du jour de ses activités et leur pointage (prénoms et noms, Présent / Absent, confirmation), avec les mêmes
  protections que le lien d'annulation. Ses activités sont choisies par
  l'administration.
- Installation existante : reprendre `deploy/nginx/seniors.conf` (`location ~ ^/(annuler|pointage)/`).
- Relecture contradictoire : anciens comptes « pointage seul » désactivés et vidés de leurs droits (une réactivation
  ne rend rien) ; seul un intervenant relié à un tel compte devient « extérieur » ; adresse de la salle quand elle
  n'est pas du site de l'activité ; lieu par défaut conservé au chargement du formulaire ; nom de lieu déjà pris
  expliqué ; message clair si la validation par lien échoue au dernier moment ; pastilles tactiles de 48 px ;
  libellé du droit « comptes » qui cite les liens de pointage.
- « Inscrire une personne » : seules les personnes dont l'adhésion de l'année de la séance (active ou renouvelée)
  comprend l'une des formules de l'activité sont proposées ; l'écran rappelle les formules acceptées.
- « Ajouter un collègue » : chaque rôle dit pour qui il est fait et ce qu'il **peut** / **ne peut pas** faire, en
  langage courant (calculé par le module des droits, donc toujours juste) ; descriptions des rôles réécrites
  (migration 0017, seulement si elles n'avaient pas été modifiées).
- Séance commencée : la séance affiche « Ajouter une personne (séance commencée) » à la place de « Inscrire une
  personne », pour une inscription de dernière minute (ajout sur place, RG-14 : dans la limite des places).
- Ajout sur place : séance complète → dépassement des places possible après confirmation, enregistré au nom de l'agent
  (inscription, séance, journal) ; animateur désigné dans la fiche de l'activité → ajout possible sur ses activités
  seulement ; intervenant extérieur : jamais (migration 0018).
