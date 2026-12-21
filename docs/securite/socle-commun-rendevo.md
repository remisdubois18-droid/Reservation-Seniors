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

### Connexion par l’annuaire et Microsoft (le message de refus unique relève du chantier 13)

| Contrôle de Rendevo | Ce qu'il ferme dans Seniors |
| --- | --- |
| Limite par adresse IP sur le départ et le retour Microsoft | Rejeux en série du retour Microsoft. |
| Échecs d'annuaire comptés avant l'envoi du mot de passe, un seul essai à la fois par compte, issue inconnue comptée comme un échec | Plus de 3 mauvais mots de passe peuvent atteindre l'annuaire et verrouiller le compte Windows de l'agent. |
| Pas de nouvel envoi du mot de passe au serveur de secours après une coupure pendant la vérification | Un essai compte double dans l'annuaire. |
| Seuil réglé d'après la politique de verrouillage de l'annuaire ; compteur propre à l'annuaire | Le compteur partagé avec les codes faux laisse passer plus de 3 échecs. |
| Un seul message de refus | Le message « trop d'essais » révèle qu'un compte existe. |
| Mot de passe fait seulement d'espaces, ou contenant le caractère nul, refusé avant tout échange | Précaution supplémentaire. |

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
