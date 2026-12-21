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

**Connexion par l’annuaire et Microsoft, suite** (chantier 13 bis, `accounts/services.py`, `accounts/directory.py`,
`accounts/views.py`, tests `accounts/tests/test_annuaire_microsoft_controles_restants.py` ; message de refus unique :
chantier 13, tests `accounts/tests/test_connexion_sans_indice.py`)

- Limite par adresse IP sur le départ et le retour Microsoft : chaque passage compte, 80 en 15 minutes au plus, puis
  refus sans échange avec Microsoft (rejeux en série du retour). Le réseau de la collectivité n'est pas limité (tous
  les agents y sortent souvent par une seule adresse).
- Mot de passe d'annuaire : échec compté avant l'envoi, un seul essai à la fois par compte, issue inconnue (coupure,
  délai, réponse inattendue) comptée comme un échec ; seul un essai certainement arrêté avant l'envoi est rendu. Au
  dernier essai permis, la suspension est posée avant l'envoi : un arrêt du serveur en plein échange ne la fait pas
  perdre. « Débloquer » ne rend qu'un essai.
- Pas de nouvel envoi du mot de passe au serveur de secours après une coupure pendant la vérification (Rendevo n'a
  qu'un serveur : la règle est propre à Seniors, qui en accepte plusieurs).
- Compteur propre à l'annuaire, distinct des codes faux. Seuil réglé par l'administrateur dans « Sécurité des
  connexions » (de 1 à 5, 3 par défaut), d'après la politique de verrouillage de l'annuaire : au moins 2 de moins que
  le seuil de la DSI. Rendevo le calcule à partir de ce seuil (`RESCO_LDAP_AD_LOCKOUT_THRESHOLD`) ; la suspension
  reste ici de 30 minutes.
- Message de refus unique, y compris « trop d'essais » pour un compte de l'annuaire et un essai déjà en cours.
- Mot de passe fait seulement d'espaces, ou contenant le caractère nul : refusé avant tout échange avec l'annuaire ou
  la base.

**Copie hors du serveur** (`scripts/copie-hors-serveur.sh`, commande `seniors-copie-hors-serveur`, tests
`core/tests/test_copie_hors_serveur.py`), reprise de `copie_hors_serveur.sh` de Rendevo :

- Copie chiffrée (AES-256, clé dérivée par PBKDF2 d'une phrase de passe tapée à l'écran, jamais écrite sur le
  serveur), clés de `/etc/seniors` et données dans deux fichiers séparés.
- La sauvegarde copiée est faite à l'instant pour cette copie, sans la table des sessions
  (`--exclude-table-data=django_session`) ; elle n'est jamais laissée en clair sur le disque.
- Empreintes SHA-256 des deux fichiers chiffrés, déposées avec eux et vérifiées avant l'ouverture ; empreinte de la
  sauvegarde dans le fichier chiffré, vérifiée à l'ouverture.
- Dépôt dans le dossier personnel du compte choisi, sans qu'un lien symbolique posé par ce compte puisse détourner
  une écriture de root ; date de la dernière copie notée, alerte au-delà de 8 jours.

## Reste à reprendre

### Avec le chantier des sauvegardes et de la restauration

| Contrôle de Rendevo | Ce qu'il ferme dans Seniors |
| --- | --- |
| Table des sessions jamais copiée dans la sauvegarde de chaque nuit (`backup.sh` ; la copie hors du serveur l'exclut déjà) | Une copie de sauvegarde volée permet de reprendre des sessions déjà passées par la double authentification (valables jusqu'à 10 h), et une restauration les fait revivre. |
| Restauration avec le rôle de l'application, en une seule transaction, arrêt à la première erreur | Une copie fabriquée pourrait exécuter des commandes avec le rôle « postgres ». |
| Empreinte SHA-256 écrite avec chaque sauvegarde de la nuit et vérifiée à la restauration (la copie hors du serveur a déjà les siennes) | Copie abîmée détectée avant la restauration. |
| Vérification, après une restauration, que la clé du serveur lit encore les secrets restaurés | Agents qui ne peuvent plus se connecter sans que personne le sache. |
| Connexion à la base fermée aux autres rôles (`REVOKE CONNECT … FROM PUBLIC`) ; valeurs des scripts vérifiées (version, dossier de retour arrière, durées) ; `umask 077` | Précautions supplémentaires. |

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

## Éviter une nouvelle divergence

**À moyen terme** : extraire le socle dans un paquet Python partagé et versionné (8 à 12 jours), rangé dans un dépôt
privé de la collectivité : `oidc`, `totp`, chiffrement, annuaire, codes de secours, et les fonctions communes des
scripts (`scripts/lib/`). Chaque solution l'installe à une version précise, avec son empreinte dans
`requirements.txt`, et garde seulement ce qui lui est propre (noms des réglages `SENIORS_…` ou `RESCO_…`, pages,
journal). Une correction du socle devient alors une nouvelle version du paquet, reprise par les deux solutions.

**En attendant** : toute correction du socle de sécurité dans l'une des deux solutions est notée dans son journal
des modifications avec la mention « Socle commun : à reporter dans Rendevo » (ou « dans Activités Seniors »), puis
ajoutée à ce document, dans la liste qui convient, jusqu'à ce qu'elle soit reprise de l'autre côté.
