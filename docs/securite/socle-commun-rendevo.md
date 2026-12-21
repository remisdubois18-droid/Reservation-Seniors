# Socle de sécurité commun avec Rendevo

Activités Seniors et Rendevo (dépôt `solution-reservation`) ont le même socle de sécurité, écrit deux fois à la main :
connexion Microsoft (`accounts/oidc.py`), annuaire (`accounts/directory.py`), double authentification
(`accounts/totp.py`), chiffrement du secret de double authentification (`core/chiffrement.py`), codes de secours,
scripts d'installation, de sauvegarde et de restauration. Les deux copies ont divergé (audit du 21 décembre 2026,
constat COD-02). Ce document dit ce qui a été repris de Rendevo, ce qui reste à reprendre et par quel chantier, et
comment éviter une nouvelle divergence.

Comparaison faite avec Rendevo 1.4.2 (branche `claude/project-thread-r4edaf`), en lecture seule.

## Repris de Rendevo

**Connexion Microsoft** (`accounts/oidc.py`, `accounts/views.py`, tests `accounts/tests/test_oidc_controles_rendevo.py`)

- Dispense du code de l'application (`SENIORS_OIDC_TRUST_MFA`) : Microsoft redemande le mot de passe et sa double
  authentification (`prompt=login`, `max_age`), et le jeton doit le prouver (`amr` contient `mfa`, `auth_time` date
  de cette tentative). Sans le réglage : `prompt=select_account` (poste partagé).
- Jeton : aucun en-tête `crit`, `jku`, `jwk`, `x5u`, `x5c` ; `kid` obligatoire ; `azp` ; `ver` = 2.0 ; compte membre
  (`acct` = 0 exigé, `idp` du locataire seulement) ; `oid` de la forme d'un GUID ; dates et `nonce` du bon type ;
  base64 strict ; en-tête et contenu qui sont des objets JSON ; émetteur comparé à l'identique.
- Fournisseur : points d'accès sur l'hôte de l'émetteur, PKCE S256 annoncé, clés de signature filtrées (`use`,
  `alg`, `key_ops`, taille, exposant) et rechargées au plus une fois par minute ; TLS 1.2 au moins ; tous les
  échanges avec le seul hôte de l'émetteur.
- Réglages : émetteur propre au locataire, locataire de la forme d'un GUID, jamais le locataire des comptes
  personnels ; identifiant d'application, secret client et fichier d'autorités vérifiés ; adresse du site en https.
- Retour : paramètre `iss` comparé à l'émetteur (RFC 9207) ; code d'erreur du fournisseur journalisé d'après une
  liste fermée ; code d'autorisation avec caractère de contrôle refusé.

**Annuaire** (`accounts/directory.py`, tests `accounts/tests/test_annuaire_controles_rendevo.py`)

- Rien n'est envoyé si le journal interne de ldap3 (qui écrit les mots de passe) est allumé.
- Aucune référence vers un autre serveur, aucun alias suivis ; nom du serveur annoncé dans la poignée de main (SNI).
- Nom affiché à l'administrateur sans caractère de contrôle ni de mise en forme invisible.
- Réglages : DN sans caractère de contrôle ; filtre unique, parenthèses équilibrées.

**Double authentification** : `accounts/totp.py` est identique dans les deux solutions ; rien à reprendre.

**Activation et appareil reconnu** (chantier 2, `accounts/activation.py`, `accounts/appareils.py`, tests
`accounts/tests/test_securite_connexions.py`)

- Téléphone enregistré seulement au bout d'un lien reçu par e-mail, ouvert dans le même navigateur, pendant les
  72 heures où l'activation est ouverte, pour tous les modes de connexion (compte local, annuaire, Microsoft). Pour un
  compte Microsoft, la connexion qui suit le lien passe par Microsoft (`prompt=login`, `max_age`, `auth_time` : voir
  plus haut).
- Cookie « appareil reconnu » (`accounts/devices.py` de Rendevo) : l'appareil habituel échappe au verrouillage du
  compte, avec son propre plafond d'essais.

**Connexion par l'annuaire et Microsoft** (chantiers 2 et 13, `accounts/services.py`, `accounts/directory.py`,
`accounts/views.py`, tests `accounts/tests/test_annuaire_budget.py` et `accounts/tests/test_connexion_sans_indice.py`)

- Un seul message de refus sur la page de connexion, quel que soit le compte (AUT-05).
- Limite par adresse IP sur le départ et le retour Microsoft (80 en un quart d'heure).
- Mot de passe de l'annuaire : compteur propre au compte, échec compté avant l'envoi (bail de 60 secondes : un seul
  essai à la fois par compte), sort inconnu compté comme un échec, erreur antérieure à l'envoi rendue (une seule
  fois : rien de plus si « Débloquer » a déjà rendu un essai pendant l'échange) ; au N-ième, la suspension est posée
  d'avance ; si l'administrateur abaisse N alors que la période compte déjà N essais, la suspension est posée sans
  rien envoyer.
- Pas de nouvel envoi du mot de passe au serveur de secours après une coupure pendant la vérification.
- Seuil tiré de la politique de verrouillage de l'annuaire (`lock_policy` de Rendevo : N = max(1, min(3, S − 2)),
  max(30, W + 5) minutes), réglé par l'administrateur dans « Sécurité des connexions » au lieu d'un réglage du
  serveur ; sans politique indiquée : 3 essais, 30 minutes, et un rappel aux administrateurs (Rendevo ferme alors la
  fonction).
- Mot de passe vide, fait seulement d'espaces ou contenant le caractère nul : refusé dès le début de la
  vérification, avant toute lecture de compte et tout bail (même message de refus), et jamais envoyé à l'annuaire.
- « Débloquer » lève la suspension de l'annuaire en ne rendant qu'un essai, sans toucher un échange en cours ; seuil
  de 1 ou 2 refusé. Écarts avec Rendevo : le compteur repart de zéro à chaque suspension (un N abaissé s'applique
  aussitôt, sans nouvel envoi, au lieu d'un modulo), bail de 60 secondes (pas de budget de temps global par essai),
  réseau de la collectivité jamais bloqué par la limite Microsoft (comme le frein global). Les trois écarts relevés
  après la version 1.20.0 (mot de passe impossible refusé trop tard, un envoi de trop après un N abaissé, deux essais
  rendus par « Débloquer » pendant un échange arrêté avant l'envoi) sont corrigés (tests
  `accounts/tests/test_annuaire_budget_ecarts.py`).

**Copie hors du serveur** (`scripts/copie-hors-serveur.sh`, commande `seniors-copie-hors-serveur`, tests
`core/tests/test_copie_hors_serveur.py`), reprise de `copie_hors_serveur.sh` de Rendevo :

- Copie chiffrée (AES-256, clé dérivée par PBKDF2 d'une phrase de passe tapée à l'écran, jamais écrite sur le
  serveur), clés de `/etc/seniors` et données dans deux fichiers séparés.
- La sauvegarde copiée est faite à l'instant pour cette copie, sans la table des sessions
  (`--exclude-table-data=django_session`) ni leur reflet `core_sessionagent` ; elle n'est jamais laissée en clair
  sur le disque.
- Empreintes SHA-256 des deux fichiers chiffrés, déposées avec eux et vérifiées avant l'ouverture ; empreinte de la
  sauvegarde dans le fichier chiffré, vérifiée à l'ouverture.
- Dépôt dans le dossier personnel du compte choisi, sans qu'un lien symbolique posé par ce compte puisse détourner
  une écriture de root ; date de la dernière copie notée, alerte au-delà de 8 jours.

**Sauvegarde de chaque nuit** (`scripts/backup.sh`, chantier 27, tests `core/tests/test_exploitation.py`), reprise de
`backup.sh` de Rendevo :

- Table des sessions jamais copiée (`--exclude-table-data=django_session`), ni la trace des sessions ouvertes des
  agents (`core_sessionagent` : adresse IP et appareil gardés seulement le temps de la session, comme
  `core_staffsession` dans Rendevo). Les agents se reconnectent après une restauration.
- Empreinte SHA-256 écrite avec chaque copie (`seniors-….dump.sha256`, vérifiable par `sha256sum -c`), retirée avec
  elle à la fin de la durée de conservation.
- Place libre vérifiée avant de commencer, restes d'une copie interrompue retirés, une seule copie à la fois, copie
  gardée seulement si `pg_restore` la relit et qu'elle contient des données.

**Restauration** (`scripts/restore.sh`, chantier 22, tests `core/tests/test_restauration.py`), reprise de `restore.sh`
de Rendevo :

- Restauration avec le compte de l'application (`runuser -u seniors -- pg_restore`, jamais le rôle « postgres » : une
  copie fabriquée ne peut rien faire de plus que l'application), en une seule transaction (`--single-transaction`),
  arrêt à la première erreur (`--exit-on-error`).
- Empreinte SHA-256 de la copie vérifiée avant tout changement (`seniors-….dump.sha256`) ; copie sans empreinte
  refusée, sauf option explicite.
- Après la restauration, `seniors-manage verifier_cle` vérifie que la clé du serveur lit encore les secrets de double
  authentification restaurés ; avertissement répété à la fin sinon.
- Bases créées fermées aux autres rôles (`REVOKE CONNECT … FROM PUBLIC`), comme la base de l'installation (aussi
  appliqué à la base d'une installation existante par la mise à jour) ; noms de base, options et fichier vérifiés
  avant usage ; `umask 077`.
- Ancienne base gardée sous un autre nom (jamais supprimée par la restauration), commentée, listée et supprimée sur
  demande (`--nettoyer`), signalée par le contrôle de la nuit au-delà de 7 jours ; retour à l'ancienne base si une
  étape qui suit l'échange échoue.

## Reste à reprendre

### Dans le socle commun (voir plus bas)

- Connexion Microsoft : disjoncteur après une panne, budget de temps par tentative, résolution du nom bornée, proxy
  sortant, avertissement avant l'expiration du secret client, commande de diagnostic, plusieurs onglets, départ par
  un formulaire (POST), dispense par « contexte d'authentification » (`acrs`).
- Annuaire : fichier d'autorité de la DSI obligatoire (aujourd'hui, sans lui, les autorités publiques du système
  sont acceptées ; doit être décidé par la DSI, qui fournit le fichier), nom du serveur vérifié dans les noms
  alternatifs du certificat seulement, adresse IP refusée, disjoncteur et budget de temps, relecture de sa propre
  entrée après la liaison.
- Chiffrement : changement de clé sans réenregistrement des téléphones (identifiant de clé dans la valeur chiffrée,
  anciennes clés acceptées, commande de rechiffrement), secret illisible journalisé.
- Installation et mise à jour : empreintes de l'archive vérifiées par les scripts eux-mêmes.

## À reporter dans Rendevo

Contrôles de Seniors absents de Rendevo, à reprendre là-bas par son propriétaire :

- Dispense du code (`RESCO_OIDC_TRUST_MFA`) à la connexion : `auth_time` doit dater de la tentative (Seniors), pas
  seulement des 10 dernières minutes (Rendevo, `_proves_mfa`).
- Copies de sauvegarde appartenant à root, dossier en 700 (celles de Rendevo appartiennent au compte de
  l'application).
- `upgrade.sh` : `check --deploy --fail-level ERROR`.
- Longueur de la clé de chiffrement vérifiée au démarrage, pas seulement au premier usage.
- Cause de chaque panne de l'annuaire et du compte Microsoft (serveur, classe et message de l'exception, sans
  mot de passe, secret ni jeton) écrite dans le journal du serveur « seniors.auth » (`core/logs.py`, constat
  COD-07).
- Tests de chaque refus de la vérification du jeton Microsoft et du document de découverte, jeu de signatures RSA
  connu (Wycheproof) et valeurs connues du chiffrement (`accounts/tests/test_oidc_refus.py`,
  `core/tests/test_chiffrement.py`, voir `cryptographie.md`) : les fonctions sont les mêmes dans Rendevo.
- Restauration : copie restaurée dans une base temporaire, puis échange des noms seulement si tout a réussi (Rendevo
  met d'abord l'ancienne base de côté, puis restaure) ; copie de précaution de l'état actuel obligatoire avant toute
  restauration.

## Éviter une nouvelle divergence

**À moyen terme** : extraire le socle dans un paquet Python partagé et versionné (8 à 12 jours), rangé dans un dépôt
privé de la collectivité : `oidc`, `totp`, chiffrement, annuaire, codes de secours, et les fonctions communes des
scripts (`scripts/lib/`). Chaque solution l'installe à une version précise, avec son empreinte dans
`requirements.txt`, et garde seulement ce qui lui est propre (noms des réglages `SENIORS_…` ou `RESCO_…`, pages,
journal). Une correction du socle devient alors une nouvelle version du paquet, reprise par les deux solutions.

**En attendant** : toute correction du socle de sécurité dans l'une des deux solutions est notée dans son journal
des modifications avec la mention « Socle commun : à reporter dans Rendevo » (ou « dans Activités Seniors »), puis
ajoutée à ce document, dans la liste qui convient, jusqu'à ce qu'elle soit reprise de l'autre côté.
