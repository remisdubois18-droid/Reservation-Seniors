**Projet de texte — à faire relire par le service juridique avant signature.**

# Composants tiers : licences et mentions obligatoires

**Activités Seniors** : application web de gestion des activités du Service Seniors (Maison des Aînés, Université du Temps de Vivre).
Inventaire établi le 4 novembre 2026 pour la version 0.1.0 (fichier `VERSION`), d'après `requirements.txt` après le passage du pilote PostgreSQL à sa version pur Python (13 paquets épinglés avec leurs empreintes SHA-256). Les licences ont été relevées dans les métadonnées (`METADATA`) **et** dans les fichiers de licence (`*.dist-info/licenses/`, ou à la racine du `*.dist-info`) des paquets installés aux mêmes versions dans l'environnement de développement (`.venv`, Python 3.13).
Mis à jour le 4 décembre 2026 pour la version 1.0.0 : Django passe de 5.2.19 à 5.2.20 (correctifs) ; fichiers de licence de la roue identiques, seule la liste des contributeurs (`AUTHORS`) change.
Mis à jour le 21 décembre 2026 (audit, constat CHA-05) : gunicorn passe de 23.0.0 à 27.0.1 (même licence MIT, années du copyright portées à 2009-2026) et psycopg de 3.2.13 à 3.3.10 (même texte de licence, contrôlé à l'identique) ; `packaging` n'est plus livré (gunicorn 27 n'en dépend plus) : **12 roues**.

> Document établi avec l'aide d'un outil d'IA à partir des fichiers réellement présents dans les paquets ; ce n'est pas un avis juridique. Il doit être relu par le service juridique de la collectivité avant la signature de la licence et de la convention, et avant toute livraison de l'archive. Les points incertains sont signalés au §10.

## 1. Portée : ces composants ne sont PAS couverts par la licence du code original

Le **code original** d'Activités Seniors (code Python, gabarits HTML, feuilles de style et scripts écrits pour ce projet, charte et pictogrammes, documentation, schéma de données) appartient à son auteur. Il est mis à la disposition de la collectivité signataire de la convention par la licence d'utilisation du fichier `LICENSE` (`LicenseRef-ActivitesSeniors-Usage-Collectivite`).

Les composants énumérés ci-dessous **ne font pas partie du code original** :

- ils appartiennent à leurs auteurs respectifs, et non à l'auteur d'Activités Seniors ou à la collectivité ;
- ils restent soumis **uniquement à leur propre licence**, que la licence du code original ne peut ni restreindre ni écarter (article 14 de `LICENSE`) ;
- en cas de contradiction, **la licence du composant tiers l'emporte pour ce composant** ;
- l'auteur du code original ne donne sur eux aucune garantie propre : leurs garanties (le plus souvent aucune) sont celles de leurs licences.

Aucun fichier de bibliothèque tierce n'est contenu dans le dépôt lui-même (§7). Les composants tiers sont installés à part, à partir des paquets officiels (§3 à §6), ou ne sont pas livrés (§8 et §9). Tout fichier du dépôt qui n'est pas désigné dans ce document est du code original.

## 2. Résumé

| Question | Réponse |
|---|---|
| Combien de paquets Python sont livrés ? | **12** roues (7 demandées directement dans `requirements.in`, 5 dépendances indirectes), téléchargées et vérifiées par leurs empreintes par `scripts/build_release.sh`, dans le dossier `wheels/` de l'archive `seniors-<version>.tar.gz`. |
| Une licence interdit-elle de les redistribuer dans l'archive ? | **Non.** Aucune licence « non commerciale », « sans redistribution » ou « copyleft fort » (GPL, AGPL) parmi les composants livrés. |
| Quelles licences ? | MIT, MIT-0, BSD à 2 et 3 clauses, **LGPL-3.0 pour `psycopg` et `ldap3`**. Pour des éléments inclus dans les roues : `PSF-2.0` (code repris de Python, dans Django et `ldap3`, §7.4 et §7.5) et `CC0-1.0 OR Apache-2.0` (implémentation d'Argon2, §6.3). Pour des données de test : `Apache-2.0` (signatures Wycheproof, §7.7). |
| Bibliothèques sous LGPL ? | `psycopg` (pilote PostgreSQL) et `ldap3` (annuaire) : **bibliothèques séparées, remplaçables**, chargées à l'exécution (§5). |
| Bibliothèques natives ? | **Aucune grande bibliothèque native n'est livrée** : le pilote PostgreSQL est la version pur Python de `psycopg`, qui utilise la bibliothèque `libpq5` de Debian (§6.1 et §9). Restent deux petits modules compilés sous licences permissives (§6.2 et §6.3). |
| Polices, images, JavaScript ou CSS tiers ? | **Aucun.** Aucune police ni bibliothèque JavaScript tierce n'est livrée. La charte et les pictogrammes viennent du prototype de l'auteur, non livré, pour ce projet : code original de l'auteur (§7, et §10 point 6). |
| Export Excel et double authentification ? | Écrits avec la **seule bibliothèque standard Python** : ni `openpyxl` ni bibliothèque TOTP n'est livrée (§7.3). |
| Outils de développement et paquets système ? | **Non distribués** (§8 et §9), cités par transparence. |

## 3. Bibliothèques Python livrées dans l'archive (dossier `wheels/`)

« Directe » : demandée dans `requirements.in` ; « indirecte » : dépendance d'une autre bibliothèque. La colonne « Métadonnée » reproduit ce que déclare le fichier `METADATA` (champ `License-Expression`, `License` ou classificateur) ; la licence SPDX retenue a été contrôlée sur le texte de licence de la roue.

| Paquet | Version | Rôle | Métadonnée | Licence retenue (SPDX) | Titulaire (fichier de licence) | Obligation | Annexe |
|---|---|---|---|---|---|---|---|
| Django | 5.2.20 | directe : framework web | `License-Expression: BSD-3-Clause` | `BSD-3-Clause` ; code issu de la bibliothèque standard Python sous `PSF-2.0` (fichier `LICENSE.python` de la roue) ; éléments tiers non servis, §7.4 | Django Software Foundation et contributeurs (fichier `AUTHORS`) | Conserver le copyright, les conditions et l'avertissement ; ne pas utiliser le nom « Django » pour promouvoir l'application | A5 |
| asgiref | 3.13.0 | indirecte (Django) | `License: BSD-3-Clause` | `BSD-3-Clause` | Django Software Foundation et contributeurs | Idem | A6 |
| sqlparse | 0.6.1 | indirecte (Django) | classificateur « BSD License » seulement | `BSD-3-Clause` (déduit du texte) | © 2016 Andi Albrecht | Idem | A9 |
| psycopg | 3.3.10 | directe : pilote PostgreSQL, en pur Python (charge la bibliothèque `libpq5` de Debian, §6.1) | `License-Expression: LGPL-3.0-only` | `LGPL-3.0-only` | Daniele Varrazzo et l'équipe Psycopg | **§5** (LGPL) | A13, A14 |
| argon2-cffi | 25.1.0 | directe : hachage Argon2id des mots de passe | `License-Expression: MIT` | `MIT` | © 2015 Hynek Schlawack et contributeurs | Conserver le copyright et le texte | A1 |
| argon2-cffi-bindings | 26.1.0 | indirecte : partie compilée | `License-Expression: MIT` | `MIT` ; embarque l'implémentation de référence d'Argon2, `CC0-1.0 OR Apache-2.0` (§6.3) | © 2021 Hynek Schlawack et contributeurs | Idem | A2, A16 |
| cffi | 2.1.1 | indirecte (argon2-cffi-bindings) | `License-Expression: MIT-0` | `MIT-0` ; embarque libffi, `MIT` (§6.2) | Armin Rigo, Maciej Fijalkowski | Aucune pour cffi ; libffi : conserver la notice | A3, A15 |
| pycparser | 3.12 | indirecte (cffi) | `License-Expression: BSD-3-Clause` | `BSD-3-Clause` | © 2008-2027 Eli Bendersky (années telles qu'écrites dans le fichier) | Conserver le copyright, les conditions et l'avertissement | A7 |
| gunicorn | 27.0.1 | directe : serveur d'application | `License-Expression: MIT` | `MIT` (fichier `dist-info/licenses/LICENSE`) | Benoît Chesneau (2009-2026), Paul J. Davis (2009-2015) | Conserver le copyright et le texte | A4 |
| segno | 1.6.6 | directe : code QR d'activation de la double authentification (`accounts/views.py`) | classificateur « BSD License » seulement | `BSD-3-Clause` (déduit du texte) | © 2016-2025 Lars Heuer | Idem | A8 |
| ldap3 | 2.9.1 | directe : connexion **facultative** des agents par l'annuaire LDAP / Active Directory ; importée par le seul fichier `accounts/directory.py`, et seulement si `SENIORS_LDAP_URI` est renseignée | `License: LGPL v3` et classificateur LGPLv3 | `LGPL-3.0-or-later` (avis `LICENSE.txt` et en-têtes des fichiers : « version 3 of the License, or (at your option) any later version ») ; extraits tiers, §7.5 | Giovanni Cannata et contributeurs | **§5** (LGPL) | A12, A13, A14 |
| pyasn1 | 0.6.5 | directe : bornée dans `requirements.in` (`>=0.6.4,<0.7`) ; c'est aussi la dépendance de `ldap3` | `License: BSD-2-Clause` | `BSD-2-Clause` | © 2005-2020 Ilya Etingof | Conserver le copyright, les conditions et l'avertissement | A11 |

Autres constats : aucune roue ne contient de fichier `NOTICE` (Apache-2.0) ; aucune dépendance facultative (« extra ») n'est installée ; `ldap3` ne déclare qu'une dépendance (`pyasn1`).

## 4. Ce que l'archive de livraison doit porter

1. **Roues non modifiées.** Ne jamais rouvrir ni retoucher une roue : chacune contient ses fichiers de licence, que l'installation recopie dans `venv/lib/python3.13/site-packages/`. Toute retouche casserait aussi l'empreinte vérifiée par `--require-hashes`.
2. **Ce fichier et `LICENSE` à la racine de l'archive.** `scripts/build_release.sh` construit l'archive à partir des fichiers **validés dans git** (`git archive` de `HEAD`) : ces fichiers doivent donc être validés avant la construction (§10, point 4).
3. **Pas d'usage du nom des auteurs** des composants (Django, auteurs des licences BSD-3-Clause) pour promouvoir l'application.
4. **Les composants sont reçus de leurs auteurs.** La collectivité les utilise sous leurs licences, indépendamment de la licence du code original.

## 5. Cas particulier : LGPL (psycopg, ldap3)

La LGPL-3.0 permet d'employer la bibliothèque dans une application dont le code original est sous licence propriétaire, **à condition de respecter ce qui suit**. `ldap3` est publiée sous « la LGPL version 3 ou, au choix, toute version ultérieure » : les conditions de la version 3 s'appliquent.

| Exigence (LGPL-3.0, article 4) | Comment elle est satisfaite |
|---|---|
| Signaler que la bibliothèque est utilisée et qu'elle est sous LGPL | Ce fichier ; article 14 de `LICENSE`. |
| Joindre le texte de la LGPL-3.0 **et** celui de la GPL-3.0 | LGPL-3.0 : présente dans les roues (`psycopg` : `LICENSE.txt` ; `ldap3` : `COPYING.LESSER.txt`) et en annexe A13. GPL-3.0 : **absente de la roue `psycopg`**, présente dans celle de `ldap3` (`COPYING.txt`), reproduite en annexe A14. |
| Permettre à l'utilisateur de remplacer la bibliothèque par une version modifiée | `psycopg` et `ldap3` sont des paquets Python **séparés**, installés dans `venv/` et importés à l'exécution : on les remplace par `pip install` d'une autre version compatible. Le code de l'application est remis en clair à la collectivité. `ldap3` n'est importée que dans `accounts/directory.py`, qui peut être réécrit avec une autre bibliothèque sans toucher au reste du code. |
| **Ne pas interdire** la modification de la bibliothèque ni la rétro-ingénierie nécessaire pour déboguer ces modifications | La licence du code original réserve expressément les licences des composants tiers (article 14 de `LICENSE`) ; ses interdits ne visent que le code original. |
| Donner accès aux sources de la bibliothèque | Les deux roues sont écrites en Python : elles **contiennent leur code source**, livré dans l'archive. Pour mémoire : `psycopg` 3.3.10, <https://github.com/psycopg/psycopg>, <https://pypi.org/project/psycopg/3.3.10/> ; `ldap3` 2.9.1, <https://github.com/cannatag/ldap3> (étiquette `v2.9.1`), <https://pypi.org/project/ldap3/2.9.1/>. |

Aucune bibliothèque sous LGPL n'est livrée sous forme compilée : `libkeyutils` (LGPL-2.1), qu'embarquait la roue
`psycopg-binary`, a quitté l'archive avec elle (§6.1).

## 6. Bibliothèques natives

### 6.1 PostgreSQL (`libpq`) : bibliothèque de Debian, non livrée

Le pilote `psycopg` est installé dans sa version **pur Python** : il charge à l'exécution la bibliothèque `libpq5` du système (paquet Debian installé par `deploy/install.sh`, §9), comme tout programme du serveur. La roue `psycopg-binary`, qui embarquait 14 bibliothèques natives copiées d'un système ancien (libpq, OpenSSL, OpenLDAP, MIT Kerberos, Cyrus SASL, PCRE, keyutils, libselinux, com_err), n'est plus utilisée : ces bibliothèques ne sont plus dans l'archive, leurs obligations de licence (textes à joindre, sources de keyutils) disparaissent, et leurs mises à jour de sécurité passent par Debian. Contrôle fait le 4 novembre 2026 : `psycopg.pq.__impl__` vaut `python`, la libpq du système est chargée et les 270 tests passent.

### 6.2 `cffi` 2.1.1 : libffi liée statiquement

Le module compilé `_cffi_backend` contient libffi (aucune dépendance dynamique vers `libffi.so`). Licence de libffi : `MIT` (annexe A15). Le fichier de licence de la roue ne mentionne que `MIT-0` : le texte de libffi est donc reproduit ici.

### 6.3 `argon2-cffi-bindings` 26.1.0 : implémentation de référence d'Argon2

Le module compilé `_ffi.abi3.so` contient l'implémentation de référence d'Argon2 (fonctions `argon2_hash`, `blake2b`…), publiée « au choix, sous Creative Commons CC0 1.0 ou Apache License 2.0 ». Option retenue : **CC0-1.0** (aucune obligation) ; texte en annexe A16.

## 7. Code original du dépôt : charte, pictogrammes, fichiers statiques

### 7.1 Constat

| Élément | Constat |
|---|---|
| Fichiers statiques | `core/static/core/seniors.css`, `seniors.js`, `sw.js` et `accueil/static/accueil/pointage.js`, `hors-connexion.js` : écrits pour le projet, « sans bibliothèque, sans compilation ». **Aucune bibliothèque JavaScript ou CSS tierce**, aucun fichier minifié, aucun en-tête de copyright tiers. |
| Polices | **Aucune police livrée** : pas de règle `@font-face`, pas de fichier `.woff`, `.ttf` ou `.otf`. Les piles `"Segoe UI", system-ui, Roboto, Arial…` ne font que *nommer* des polices déjà présentes sur l'appareil. |
| Images | `core/static/core/icone.svg` (rond prune et anneau blanc) et ses rendus `icone-192.png`, `icone-512.png` (mêmes couleurs, sans métadonnées) : dessin repris de l'icône du prototype. Aucune autre image. |
| Ressources externes | Aucun `<script>`, `<link>` ni `@import` vers un autre domaine ; pas de CDN, pas de police distante. |
| `docs/maquette/Prototype_Application_Service_Seniors.html` | Prototype de l'auteur (environ 250 Ko, données fictives) : aucune bibliothèque tierce, aucune ressource externe. Conservé par l'auteur ; non livré dans l'archive. |

### 7.2 Charte et pictogrammes (`core/charte.py`)

La charte (8 couleurs d'activité avec leurs teintes claires) et les **56 pictogrammes SVG** (tracés de 24 × 24 points) de `core/charte.py` viennent du **prototype de l'auteur** (non livré) (`docs/maquette/`) : **code original de l'auteur**. Contrôle fait le 4 novembre 2026 : 6 des 8 couleurs et 48 des 56 tracés figurent à l'identique dans le prototype ; les autres (couleurs « ardoise » et « sarcelle » ; pictogrammes `wifiOff`, `logout`, `trash`, `repeat`, `a_art`, `a_music`, `a_book`, `a_games`) ont été dessinés pendant le développement. Parmi eux, `logout`, `repeat`, `trash`, `wifiOff` et `a_music`, dont une première version suivait de près des icônes courantes des jeux Feather et Lucide, ont été **redessinés le 4 novembre 2026 avec une construction propre** (autre découpage et autres coordonnées) : aucun tracé n'est repris d'un jeu d'icônes public. La palette prune, vert et papier crème est inspirée de Rendevo, autre logiciel du même auteur.

### 7.3 Fonctions écrites avec la seule bibliothèque standard Python

| Fonction | Fichier | Bibliothèques utilisées |
|---|---|---|
| Export Excel des statistiques (fichier .xlsx) | `statistiques/xlsx.py` | `zipfile`, `xml.sax.saxutils`, `datetime`, `re`, `io` ; `openpyxl` sert seulement à relire le fichier dans les tests (outil de développement, §8) |
| Codes de double authentification (TOTP, RFC 6238) | `accounts/totp.py` | `hmac`, `hashlib`, `secrets`, `base64`, `struct`, `time` |
| Chiffrement du secret TOTP en base | `core/chiffrement.py` | `hmac`, `hashlib`, `secrets` |
| Connexion par le compte Microsoft (OpenID Connect) | `accounts/oidc.py` | `urllib`, `ssl`, `json`, `hashlib`, `hmac` |

La bibliothèque standard Python (`PSF-2.0`) est fournie par le paquet `python3` de Debian sur le serveur ; elle n'est pas dans l'archive (§9). Seuls le code QR (`segno`) et le hachage des mots de passe (`argon2-cffi`) font appel à des bibliothèques tierces pour ces fonctions.

### 7.4 Éléments tiers à l'intérieur de la roue Django

Ils voyagent dans la roue Django avec leurs fichiers de licence. L'application n'active pas `django.contrib.admin` (absent de `INSTALLED_APPS`) : les fichiers statiques de l'administration Django **ne sont ni collectés ni servis**. Ils ne doivent pas être retirés de la roue (empreinte).

| Contenu (roue Django 5.2.20) | Licence | Utilisé par Activités Seniors ? |
|---|---|---|
| jQuery 3.7.1, Select2 4.0.13, XRegExp (`contrib/admin/static/admin/js/vendor/`) | `MIT` | Non |
| Icônes de l'administration (`contrib/admin/static/admin/img/`), dérivées de Font Awesome | `MIT` (conversion SVG) ; Django cite la SIL OFL 1.1 pour la police d'origine | Non |
| Liaisons GEOS et GDAL (`contrib/gis/`) | `BSD-3-Clause` | Non |
| `django.dispatch`, dérivé de PyDispatcher | `BSD-3-Clause` | Oui (noyau de Django) |
| Code recopié de la bibliothèque standard Python | `PSF-2.0` (`LICENSE.python`) | Oui (noyau de Django) |

### 7.5 Extraits tiers à l'intérieur de la roue `ldap3`

| Fichier | Contenu tiers | Licence | Chargé ? |
|---|---|---|---|
| `ldap3/utils/ordDict.py` | Classe `OrderedDict` de Raymond Hettinger (2009) | `MIT` (mention dans le fichier, annexe A12) | Non (Python 2 seulement) |
| `ldap3/utils/tls_backport.py` | Contrôle du nom d'hôte d'un certificat, repris de la bibliothèque standard de Python 3.4.3 | Code d'origine sous `PSF-2.0`, placé par l'auteur de `ldap3` dans un fichier sous LGPL | Oui, quand `ldap3` est chargée (Python 3.12 a retiré `ssl.match_hostname`) |
| `ldap3/protocol/rfc4511.py` | Module ASN.1 de la RFC 4511, « Copyright (C) The Internet Society (2006) » | Règles de l'IETF pour les RFC | Oui, quand `ldap3` est chargée |

### 7.6 Données tierces livrées : empreintes de mots de passe compromis

`accounts/donnees/empreintes_compromises.txt` contient les empreintes SHA-1 (et seulement elles, jamais les mots de
passe) de 10 702 mots de passe tirés de deux listes publiques de mots de passe divulgués du projet **SecLists**
(`Passwords/Common-Credentials/Pwdb_top-1000000.txt` et `xato-net-10-million-passwords-1000000.txt`), limités à ceux
qui passeraient les autres règles de l'application (12 caractères, trois sortes). Licence `MIT` (annexe A17). Le
fichier sert au refus des mots de passe compromis (`accounts/validators.py`), sans aucun appel extérieur.
`accounts/donnees/mots_de_passe_courants.txt` (mots de passe et mots courants en France) est écrit pour le projet.

### 7.7 Données de test tierces : signatures RSA connues (Wycheproof)

`accounts/tests/vecteurs/wycheproof_rsa_pkcs1_sha256.json` reprend, sous une forme compacte (clé publique, message,
signature, résultat attendu ; aucune clé privée), les 518 cas de vérification de signatures RSA PKCS#1 v1.5 avec
SHA-256 des fichiers `testvectors_v1/rsa_signature_2048_sha256_test.json` et `rsa_signature_3072_sha256_test.json`
du projet **Wycheproof** (dépôt C2SP/wycheproof, à l'origine Google). Licence `Apache-2.0` (texte en annexe A18 ; le
projet ne publie pas de fichier `NOTICE`). Données de test seulement (`accounts/tests/test_oidc_refus.py`) : elles
voyagent dans l'archive avec les tests, l'application ne les lit jamais.

## 8. Outils de développement et de test (non distribués)

Ils ne figurent ni dans `requirements.txt` ni dans l'archive (l'archive contient les scripts de test `e2e/*.js` et `e2e/package.json`, mais ni Playwright, ni axe-core, ni Chromium) : aucune obligation de redistribution. Cités par transparence, versions constatées sur le poste de développement :

- **ruff** 0.15.22 : `MIT` (analyse statique).
- **pip-audit** 2.10.1 : `Apache-2.0` (classificateur ; failles connues des dépendances).
- **coverage** 7.18.0 : `Apache-2.0` (couverture des tests).
- **pip-tools** 7.7.0 : `BSD-3-Clause` (régénération de `requirements.txt` et `requirements-dev.txt`).
- **cyclonedx-bom** 9.0.2 : `Apache-2.0` (inventaire CycloneDX des bibliothèques, joint au kit ; l'inventaire produit décrit les composants, il ne contient aucun code de l'outil).
- **openpyxl** 3.1.5 : `MIT`, avec sa dépendance **et_xmlfile** 2.0.0 : `MIT` (relecture des fichiers .xlsx dans les tests seulement).
- **shellcheck-py** 0.10.0.1 : enveloppe `MIT` ; **le programme ShellCheck qu'elle contient est sous GPL version 3** (mention lue dans le binaire). Programme séparé, exécuté sur les scripts shell ; à ne jamais inclure dans l'archive.
- **playwright** (Node.js) 1.63.0 : `Apache-2.0` ; utilisé par les tests de bout en bout `e2e/*.js`, il télécharge un navigateur Chromium, non distribué.
- **axe-core** (Node.js) 4.14.1 : `MPL-2.0` ; contrôles d'accessibilité de `e2e/accessibilite.js` et `e2e/menu_tablette.js`, injecté dans les pages testées, jamais dans l'application. Versions et empreintes de ces deux outils : `e2e/package-lock.json` ; installés par `npm ci` dans `e2e/node_modules/` (non suivi par git, absent de l'archive).

Leurs versions exactes et leurs empreintes sont dans `requirements-dev.txt` ; leurs dépendances n'ont pas été inventoriées.

## 9. Paquets système Debian installés par `deploy/install.sh` (non distribués)

`install.sh` installe `python3`, `python3-venv`, `postgresql`, `libpq5`, `nginx` et `curl` depuis le dépôt Debian de la DSI. Ces paquets **ne sont pas dans l'archive** ; ce sont des programmes et des bibliothèques du système, utilisés sans modification (`libpq5` est chargée à l'exécution par `psycopg`, §6.1). Licences principales, à titre indicatif (référence : `/usr/share/doc/<paquet>/copyright` sur le serveur) : Python 3.13 `PSF-2.0` (`python3 -m venv` installe aussi `pip`, `MIT`) ; PostgreSQL et sa bibliothèque cliente `libpq5` (chargée par `psycopg`, §6.1) `PostgreSQL` ; nginx `BSD-2-Clause` ; curl licence « curl » (de type MIT).

## 10. Points douteux et décisions à prendre

Priorités : **[A]** à traiter avant la première livraison ; **[B]** à décider ; **[C]** information.

1. **[Réglé] Bibliothèques natives de `psycopg-binary`.** La roue a été remplacée le 4 novembre 2026 par `psycopg` pur Python et la bibliothèque `libpq5` de Debian (§6.1) : les 14 bibliothèques embarquées ont quitté l'archive avec leurs obligations, et leurs mises à jour de sécurité passent par Debian.
2. **[Réglé] Bibliothèques embarquées anciennes, invisibles pour `pip-audit`.** Disparues avec le point 1 (Kerberos 1.15.1, PCRE 8.32, keyutils 1.5.8 d'un système de type CentOS 7) ; libpq est maintenue par Debian.
3. **[A] Roues réellement livrées.** `scripts/build_release.sh` télécharge les roues en préférant la plateforme `manylinux2014` / `manylinux_2_17` (celle de l'inventaire), puis `manylinux_2_26` et `manylinux_2_28` pour les paquets qui n'existent qu'ainsi (`argon2-cffi-bindings`). Seules `cffi` et `argon2-cffi-bindings` contiennent du code compilé (§6.2 et §6.3). Après la construction, vérifier que le dossier `wheels/` contient 12 roues et aucune roue `psycopg_binary`.
4. **[Réglé] `LICENSE`, ce fichier et `docs/juridique/` doivent être validés dans git** avant de construire l'archive (elle est faite à partir de `HEAD`) : `scripts/build_release.sh` refuse désormais de construire sans eux.
5. **[Réglé] Sources des composants LGPL.** `psycopg` et `ldap3`, seules bibliothèques sous LGPL livrées, sont écrites en Python : leurs roues contiennent leur code source. Plus aucune partie sous LGPL n'est livrée sous forme compilée (point 1).
6. **[Réglé] Pictogrammes dessinés pendant le développement (§7.2).** Les cinq tracés proches des jeux Feather (`MIT`) et Lucide (`ISC`) (`logout`, `repeat`, `trash`, `wifiOff`, `a_music`) ont été redessinés le 4 novembre 2026 avec une construction propre : aucune mention de ces jeux n'est nécessaire. Les autres pictogrammes suivent seulement les conventions de dessin habituelles (grille de 24 points, traits arrondis) pour des formes courantes (maison, calendrier, loupe…).
7. **[C] Mention des bibliothèques LGPL dans le `README.md`.** La section « Licence et propriété du code » renvoie à ce fichier ; on peut y citer `psycopg` et `ldap3` comme bibliothèques sous LGPL, remplaçables.
8. **[C] Contenus de l'administration Django dans la roue (§7.4).** Sans effet tant que `django.contrib.admin` n'est pas activé ; sinon, vérifier les mentions exigées pour les icônes dérivées de Font Awesome.
9. **[C] Outils de développement (§8).** ShellCheck (GPL) et Chromium ne doivent jamais être inclus dans l'archive.
10. **[C] Noms et marques.** « Django », « PostgreSQL », « Debian », « nginx », « Python », « Microsoft », « Active Directory », « Excel », « QR Code » (marque de DENSO WAVE) sont cités à titre descriptif ; rien ne doit suggérer que ces projets ou sociétés cautionnent l'application.
11. **[C] Limites de cet inventaire.** (a) Les licences ont été lues dans les paquets installés dans `.venv`, aux versions et empreintes de `requirements.txt`. (b) Les textes de libffi et de l'implémentation de référence d'Argon2 (annexes A15 et A16) ne sont pas dans les roues : ils proviennent des projets d'origine. (c) Les dépendances des outils de développement et les licences des paquets Debian ne sont qu'indicatives. (d) L'origine des pictogrammes repose sur la comparaison avec le prototype ; les cinq tracés proches de jeux publics ont été redessinés (point 6).
12. **[C] Extraits tiers de `ldap3` (§7.5).** La roue est redistribuée sans modification : aucune action, sauf si du code de `ldap3` était un jour modifié ou copié dans le dépôt (reprendre alors ses mentions).

## 11. Annexe : textes des licences et mentions

Les textes des annexes A1 à A14 sont ceux **des fichiers des roues** (copie exacte, aux fins de ligne et aux espaces de fin de ligne près). Les autres proviennent des projets d'origine (§10, point 11). Les annexes longues sont repliées.

### A1. MIT : argon2-cffi 25.1.0

Source du texte : roue argon2_cffi-25.1.0, `dist-info/licenses/LICENSE`.

```text
The MIT License (MIT)

Copyright (c) 2015 Hynek Schlawack and the argon2-cffi contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### A2. MIT : argon2-cffi-bindings 26.1.0

Source du texte : roue argon2_cffi_bindings-26.1.0, `dist-info/licenses/LICENSE`.

```text
The MIT License (MIT)

Copyright (c) 2021 Hynek Schlawack and the argon2-cffi-bindings contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### A3. MIT-0 : cffi 2.1.1

Source du texte : roue cffi-2.1.1, `dist-info/licenses/LICENSE`.

```text
Except when otherwise stated (look for LICENSE files in directories or
information at the beginning of each file) all software and
documentation is licensed as follows:

    MIT No Attribution

    Permission is hereby granted, free of charge, to any person
    obtaining a copy of this software and associated documentation
    files (the "Software"), to deal in the Software without
    restriction, including without limitation the rights to use,
    copy, modify, merge, publish, distribute, sublicense, and/or
    sell copies of the Software, and to permit persons to whom the
    Software is furnished to do so.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
    OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
    THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
    FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
    DEALINGS IN THE SOFTWARE.
```

### A4. MIT : gunicorn 27.0.1

Source du texte : roue gunicorn-27.0.1, `dist-info/licenses/LICENSE`.

```text
2009-2026 (c) Benoît Chesneau <benoitc@gunicorn.org>
2009-2015 (c) Paul J. Davis <paul.joseph.davis@gmail.com>

Permission is hereby granted, free of charge, to any person
obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use,
copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
OTHER DEALINGS IN THE SOFTWARE.
```

### A5. BSD-3-Clause : Django 5.2.20

Source du texte : roue django-5.2.20, `dist-info/licenses/LICENSE`.

La roue contient aussi `LICENSE.python` (licence `PSF-2.0` du code repris de la bibliothèque standard Python) et `AUTHORS` (liste des contributeurs), conservés avec elle et non reproduits ici ; les licences des éléments du §7.4 sont dans leurs sous-dossiers.

```text
Copyright (c) Django Software Foundation and individual contributors.
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

    1. Redistributions of source code must retain the above copyright notice,
       this list of conditions and the following disclaimer.

    2. Redistributions in binary form must reproduce the above copyright
       notice, this list of conditions and the following disclaimer in the
       documentation and/or other materials provided with the distribution.

    3. Neither the name of Django nor the names of its contributors may be used
       to endorse or promote products derived from this software without
       specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### A6. BSD-3-Clause : asgiref 3.13.0

Source du texte : roue asgiref-3.13.0, `dist-info/licenses/LICENSE`.

```text
Copyright (c) Django Software Foundation and individual contributors.
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

    1. Redistributions of source code must retain the above copyright notice,
       this list of conditions and the following disclaimer.

    2. Redistributions in binary form must reproduce the above copyright
       notice, this list of conditions and the following disclaimer in the
       documentation and/or other materials provided with the distribution.

    3. Neither the name of Django nor the names of its contributors may be used
       to endorse or promote products derived from this software without
       specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### A7. BSD-3-Clause : pycparser 3.12

Source du texte : roue pycparser-3.12, `dist-info/licenses/LICENSE`.

```text
pycparser -- A C parser in Python

Copyright (c) 2008-2027, Eli Bendersky
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.
* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.
* Neither the name of the copyright holder nor the names of its contributors may
  be used to endorse or promote products derived from this software without
  specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE
GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT
OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### A8. BSD-3-Clause : segno 1.6.6

Source du texte : roue segno-1.6.6, `dist-info/licenses/LICENSE`.

```text
Copyright (c) 2016 - 2025, Lars Heuer
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### A9. BSD-3-Clause : sqlparse 0.6.1

Source du texte : roue sqlparse-0.6.1, `dist-info/licenses/LICENSE`.

```text
Copyright (c) 2016, Andi Albrecht <albrecht.andi@gmail.com>
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

    * Redistributions of source code must retain the above copyright notice,
      this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright notice,
      this list of conditions and the following disclaimer in the documentation
      and/or other materials provided with the distribution.
    * Neither the name of the authors nor the names of its contributors may be
      used to endorse or promote products derived from this software without
      specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### A10. (sans objet) packaging

`packaging` n'est plus livré depuis le passage à gunicorn 27, qui n'en dépend plus : aucun texte à joindre. Le numéro
est gardé pour ne pas changer les renvois aux annexes suivantes.

### A11. BSD-2-Clause : pyasn1 0.6.5

Source du texte : roue pyasn1-0.6.5, `dist-info/licenses/LICENSE.rst`.

```text
Copyright (c) 2005-2020, Ilya Etingof <etingof@gmail.com>
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

  * Redistributions of source code must retain the above copyright notice,
    this list of conditions and the following disclaimer.

  * Redistributions in binary form must reproduce the above copyright notice,
    this list of conditions and the following disclaimer in the documentation
    and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```

### A12. ldap3 2.9.1 : avis de licence de l'auteur et mention MIT de `ldap3/utils/ordDict.py`

Source du texte : roue ldap3-2.9.1, `dist-info/LICENSE.txt` (avis de Giovanni Cannata ; les textes de la LGPL-3.0 et de la GPL-3.0 auxquels il renvoie sont en annexes A13 et A14), puis l'en-tête du fichier `ldap3/utils/ordDict.py`.

```text
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Lesser General Public License as published
by the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public License
along with this program in the COPYING and COPYING.LESSER files.
If not, see <http://www.gnu.org/licenses/>.
```

```text
# Copyright (c) 2009 Raymond Hettinger
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation files
# (the "Software"), to deal in the Software without restriction,
# including without limitation the rights to use, copy, modify, merge,
# publish, distribute, sublicense, and/or sell copies of the Software,
# and to permit persons to whom the Software is furnished to do so,
# subject to the following conditions:
#
#     The above copyright notice and this permission notice shall be
#     included in all copies or substantial portions of the Software.
#
#     THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
#     EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
#     OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
#     NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
#     HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
#     WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#     FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
#     OTHER DEALINGS IN THE SOFTWARE.
```

### A13. LGPL-3.0 : psycopg 3.3.10 (`LGPL-3.0-only`), ldap3 2.9.1 (`LGPL-3.0-or-later`)

Source du texte : roue psycopg-3.3.10, `dist-info/licenses/LICENSE.txt`. Même texte dans la roue ldap3-2.9.1, `dist-info/COPYING.LESSER.txt`, à une adresse près (`http://fsf.org/` au lieu de `https://fsf.org/`).

<details>
<summary>Afficher le texte (A13)</summary>

```text
                   GNU LESSER GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007

 Copyright (C) 2007 Free Software Foundation, Inc. <https://fsf.org/>
 Everyone is permitted to copy and distribute verbatim copies
 of this license document, but changing it is not allowed.


  This version of the GNU Lesser General Public License incorporates
the terms and conditions of version 3 of the GNU General Public
License, supplemented by the additional permissions listed below.

  0. Additional Definitions.

  As used herein, "this License" refers to version 3 of the GNU Lesser
General Public License, and the "GNU GPL" refers to version 3 of the GNU
General Public License.

  "The Library" refers to a covered work governed by this License,
other than an Application or a Combined Work as defined below.

  An "Application" is any work that makes use of an interface provided
by the Library, but which is not otherwise based on the Library.
Defining a subclass of a class defined by the Library is deemed a mode
of using an interface provided by the Library.

  A "Combined Work" is a work produced by combining or linking an
Application with the Library.  The particular version of the Library
with which the Combined Work was made is also called the "Linked
Version".

  The "Minimal Corresponding Source" for a Combined Work means the
Corresponding Source for the Combined Work, excluding any source code
for portions of the Combined Work that, considered in isolation, are
based on the Application, and not on the Linked Version.

  The "Corresponding Application Code" for a Combined Work means the
object code and/or source code for the Application, including any data
and utility programs needed for reproducing the Combined Work from the
Application, but excluding the System Libraries of the Combined Work.

  1. Exception to Section 3 of the GNU GPL.

  You may convey a covered work under sections 3 and 4 of this License
without being bound by section 3 of the GNU GPL.

  2. Conveying Modified Versions.

  If you modify a copy of the Library, and, in your modifications, a
facility refers to a function or data to be supplied by an Application
that uses the facility (other than as an argument passed when the
facility is invoked), then you may convey a copy of the modified
version:

   a) under this License, provided that you make a good faith effort to
   ensure that, in the event an Application does not supply the
   function or data, the facility still operates, and performs
   whatever part of its purpose remains meaningful, or

   b) under the GNU GPL, with none of the additional permissions of
   this License applicable to that copy.

  3. Object Code Incorporating Material from Library Header Files.

  The object code form of an Application may incorporate material from
a header file that is part of the Library.  You may convey such object
code under terms of your choice, provided that, if the incorporated
material is not limited to numerical parameters, data structure
layouts and accessors, or small macros, inline functions and templates
(ten or fewer lines in length), you do both of the following:

   a) Give prominent notice with each copy of the object code that the
   Library is used in it and that the Library and its use are
   covered by this License.

   b) Accompany the object code with a copy of the GNU GPL and this license
   document.

  4. Combined Works.

  You may convey a Combined Work under terms of your choice that,
taken together, effectively do not restrict modification of the
portions of the Library contained in the Combined Work and reverse
engineering for debugging such modifications, if you also do each of
the following:

   a) Give prominent notice with each copy of the Combined Work that
   the Library is used in it and that the Library and its use are
   covered by this License.

   b) Accompany the Combined Work with a copy of the GNU GPL and this license
   document.

   c) For a Combined Work that displays copyright notices during
   execution, include the copyright notice for the Library among
   these notices, as well as a reference directing the user to the
   copies of the GNU GPL and this license document.

   d) Do one of the following:

       0) Convey the Minimal Corresponding Source under the terms of this
       License, and the Corresponding Application Code in a form
       suitable for, and under terms that permit, the user to
       recombine or relink the Application with a modified version of
       the Linked Version to produce a modified Combined Work, in the
       manner specified by section 6 of the GNU GPL for conveying
       Corresponding Source.

       1) Use a suitable shared library mechanism for linking with the
       Library.  A suitable mechanism is one that (a) uses at run time
       a copy of the Library already present on the user's computer
       system, and (b) will operate properly with a modified version
       of the Library that is interface-compatible with the Linked
       Version.

   e) Provide Installation Information, but only if you would otherwise
   be required to provide such information under section 6 of the
   GNU GPL, and only to the extent that such information is
   necessary to install and execute a modified version of the
   Combined Work produced by recombining or relinking the
   Application with a modified version of the Linked Version. (If
   you use option 4d0, the Installation Information must accompany
   the Minimal Corresponding Source and Corresponding Application
   Code. If you use option 4d1, you must provide the Installation
   Information in the manner specified by section 6 of the GNU GPL
   for conveying Corresponding Source.)

  5. Combined Libraries.

  You may place library facilities that are a work based on the
Library side by side in a single library together with other library
facilities that are not Applications and are not covered by this
License, and convey such a combined library under terms of your
choice, if you do both of the following:

   a) Accompany the combined library with a copy of the same work based
   on the Library, uncombined with any other library facilities,
   conveyed under the terms of this License.

   b) Give prominent notice with the combined library that part of it
   is a work based on the Library, and explaining where to find the
   accompanying uncombined form of the same work.

  6. Revised Versions of the GNU Lesser General Public License.

  The Free Software Foundation may publish revised and/or new versions
of the GNU Lesser General Public License from time to time. Such new
versions will be similar in spirit to the present version, but may
differ in detail to address new problems or concerns.

  Each version is given a distinguishing version number. If the
Library as you received it specifies that a certain numbered version
of the GNU Lesser General Public License "or any later version"
applies to it, you have the option of following the terms and
conditions either of that published version or of any later version
published by the Free Software Foundation. If the Library as you
received it does not specify a version number of the GNU Lesser
General Public License, you may choose any version of the GNU Lesser
General Public License ever published by the Free Software Foundation.

  If the Library as you received it specifies that a proxy can decide
whether future versions of the GNU Lesser General Public License shall
apply, that proxy's public statement of acceptance of any version is
permanent authorization for you to choose that version for the
Library.
```

</details>

### A14. GPL-3.0 : texte à joindre à la LGPL-3.0 (article 4 de la LGPL)

Source du texte : roue ldap3-2.9.1, `dist-info/COPYING.txt` ; ce texte est absent de la roue psycopg.

<details>
<summary>Afficher le texte (A14)</summary>

```text
                    GNU GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007

 Copyright (C) 2007 Free Software Foundation, Inc. <http://fsf.org/>
 Everyone is permitted to copy and distribute verbatim copies
 of this license document, but changing it is not allowed.

                            Preamble

  The GNU General Public License is a free, copyleft license for
software and other kinds of works.

  The licenses for most software and other practical works are designed
to take away your freedom to share and change the works.  By contrast,
the GNU General Public License is intended to guarantee your freedom to
share and change all versions of a program--to make sure it remains free
software for all its users.  We, the Free Software Foundation, use the
GNU General Public License for most of our software; it applies also to
any other work released this way by its authors.  You can apply it to
your programs, too.

  When we speak of free software, we are referring to freedom, not
price.  Our General Public Licenses are designed to make sure that you
have the freedom to distribute copies of free software (and charge for
them if you wish), that you receive source code or can get it if you
want it, that you can change the software or use pieces of it in new
free programs, and that you know you can do these things.

  To protect your rights, we need to prevent others from denying you
these rights or asking you to surrender the rights.  Therefore, you have
certain responsibilities if you distribute copies of the software, or if
you modify it: responsibilities to respect the freedom of others.

  For example, if you distribute copies of such a program, whether
gratis or for a fee, you must pass on to the recipients the same
freedoms that you received.  You must make sure that they, too, receive
or can get the source code.  And you must show them these terms so they
know their rights.

  Developers that use the GNU GPL protect your rights with two steps:
(1) assert copyright on the software, and (2) offer you this License
giving you legal permission to copy, distribute and/or modify it.

  For the developers' and authors' protection, the GPL clearly explains
that there is no warranty for this free software.  For both users' and
authors' sake, the GPL requires that modified versions be marked as
changed, so that their problems will not be attributed erroneously to
authors of previous versions.

  Some devices are designed to deny users access to install or run
modified versions of the software inside them, although the manufacturer
can do so.  This is fundamentally incompatible with the aim of
protecting users' freedom to change the software.  The systematic
pattern of such abuse occurs in the area of products for individuals to
use, which is precisely where it is most unacceptable.  Therefore, we
have designed this version of the GPL to prohibit the practice for those
products.  If such problems arise substantially in other domains, we
stand ready to extend this provision to those domains in future versions
of the GPL, as needed to protect the freedom of users.

  Finally, every program is threatened constantly by software patents.
States should not allow patents to restrict development and use of
software on general-purpose computers, but in those that do, we wish to
avoid the special danger that patents applied to a free program could
make it effectively proprietary.  To prevent this, the GPL assures that
patents cannot be used to render the program non-free.

  The precise terms and conditions for copying, distribution and
modification follow.

                       TERMS AND CONDITIONS

  0. Definitions.

  "This License" refers to version 3 of the GNU General Public License.

  "Copyright" also means copyright-like laws that apply to other kinds of
works, such as semiconductor masks.

  "The Program" refers to any copyrightable work licensed under this
License.  Each licensee is addressed as "you".  "Licensees" and
"recipients" may be individuals or organizations.

  To "modify" a work means to copy from or adapt all or part of the work
in a fashion requiring copyright permission, other than the making of an
exact copy.  The resulting work is called a "modified version" of the
earlier work or a work "based on" the earlier work.

  A "covered work" means either the unmodified Program or a work based
on the Program.

  To "propagate" a work means to do anything with it that, without
permission, would make you directly or secondarily liable for
infringement under applicable copyright law, except executing it on a
computer or modifying a private copy.  Propagation includes copying,
distribution (with or without modification), making available to the
public, and in some countries other activities as well.

  To "convey" a work means any kind of propagation that enables other
parties to make or receive copies.  Mere interaction with a user through
a computer network, with no transfer of a copy, is not conveying.

  An interactive user interface displays "Appropriate Legal Notices"
to the extent that it includes a convenient and prominently visible
feature that (1) displays an appropriate copyright notice, and (2)
tells the user that there is no warranty for the work (except to the
extent that warranties are provided), that licensees may convey the
work under this License, and how to view a copy of this License.  If
the interface presents a list of user commands or options, such as a
menu, a prominent item in the list meets this criterion.

  1. Source Code.

  The "source code" for a work means the preferred form of the work
for making modifications to it.  "Object code" means any non-source
form of a work.

  A "Standard Interface" means an interface that either is an official
standard defined by a recognized standards body, or, in the case of
interfaces specified for a particular programming language, one that
is widely used among developers working in that language.

  The "System Libraries" of an executable work include anything, other
than the work as a whole, that (a) is included in the normal form of
packaging a Major Component, but which is not part of that Major
Component, and (b) serves only to enable use of the work with that
Major Component, or to implement a Standard Interface for which an
implementation is available to the public in source code form.  A
"Major Component", in this context, means a major essential component
(kernel, window system, and so on) of the specific operating system
(if any) on which the executable work runs, or a compiler used to
produce the work, or an object code interpreter used to run it.

  The "Corresponding Source" for a work in object code form means all
the source code needed to generate, install, and (for an executable
work) run the object code and to modify the work, including scripts to
control those activities.  However, it does not include the work's
System Libraries, or general-purpose tools or generally available free
programs which are used unmodified in performing those activities but
which are not part of the work.  For example, Corresponding Source
includes interface definition files associated with source files for
the work, and the source code for shared libraries and dynamically
linked subprograms that the work is specifically designed to require,
such as by intimate data communication or control flow between those
subprograms and other parts of the work.

  The Corresponding Source need not include anything that users
can regenerate automatically from other parts of the Corresponding
Source.

  The Corresponding Source for a work in source code form is that
same work.

  2. Basic Permissions.

  All rights granted under this License are granted for the term of
copyright on the Program, and are irrevocable provided the stated
conditions are met.  This License explicitly affirms your unlimited
permission to run the unmodified Program.  The output from running a
covered work is covered by this License only if the output, given its
content, constitutes a covered work.  This License acknowledges your
rights of fair use or other equivalent, as provided by copyright law.

  You may make, run and propagate covered works that you do not
convey, without conditions so long as your license otherwise remains
in force.  You may convey covered works to others for the sole purpose
of having them make modifications exclusively for you, or provide you
with facilities for running those works, provided that you comply with
the terms of this License in conveying all material for which you do
not control copyright.  Those thus making or running the covered works
for you must do so exclusively on your behalf, under your direction
and control, on terms that prohibit them from making any copies of
your copyrighted material outside their relationship with you.

  Conveying under any other circumstances is permitted solely under
the conditions stated below.  Sublicensing is not allowed; section 10
makes it unnecessary.

  3. Protecting Users' Legal Rights From Anti-Circumvention Law.

  No covered work shall be deemed part of an effective technological
measure under any applicable law fulfilling obligations under article
11 of the WIPO copyright treaty adopted on 20 December 1996, or
similar laws prohibiting or restricting circumvention of such
measures.

  When you convey a covered work, you waive any legal power to forbid
circumvention of technological measures to the extent such circumvention
is effected by exercising rights under this License with respect to
the covered work, and you disclaim any intention to limit operation or
modification of the work as a means of enforcing, against the work's
users, your or third parties' legal rights to forbid circumvention of
technological measures.

  4. Conveying Verbatim Copies.

  You may convey verbatim copies of the Program's source code as you
receive it, in any medium, provided that you conspicuously and
appropriately publish on each copy an appropriate copyright notice;
keep intact all notices stating that this License and any
non-permissive terms added in accord with section 7 apply to the code;
keep intact all notices of the absence of any warranty; and give all
recipients a copy of this License along with the Program.

  You may charge any price or no price for each copy that you convey,
and you may offer support or warranty protection for a fee.

  5. Conveying Modified Source Versions.

  You may convey a work based on the Program, or the modifications to
produce it from the Program, in the form of source code under the
terms of section 4, provided that you also meet all of these conditions:

    a) The work must carry prominent notices stating that you modified
    it, and giving a relevant date.

    b) The work must carry prominent notices stating that it is
    released under this License and any conditions added under section
    7.  This requirement modifies the requirement in section 4 to
    "keep intact all notices".

    c) You must license the entire work, as a whole, under this
    License to anyone who comes into possession of a copy.  This
    License will therefore apply, along with any applicable section 7
    additional terms, to the whole of the work, and all its parts,
    regardless of how they are packaged.  This License gives no
    permission to license the work in any other way, but it does not
    invalidate such permission if you have separately received it.

    d) If the work has interactive user interfaces, each must display
    Appropriate Legal Notices; however, if the Program has interactive
    interfaces that do not display Appropriate Legal Notices, your
    work need not make them do so.

  A compilation of a covered work with other separate and independent
works, which are not by their nature extensions of the covered work,
and which are not combined with it such as to form a larger program,
in or on a volume of a storage or distribution medium, is called an
"aggregate" if the compilation and its resulting copyright are not
used to limit the access or legal rights of the compilation's users
beyond what the individual works permit.  Inclusion of a covered work
in an aggregate does not cause this License to apply to the other
parts of the aggregate.

  6. Conveying Non-Source Forms.

  You may convey a covered work in object code form under the terms
of sections 4 and 5, provided that you also convey the
machine-readable Corresponding Source under the terms of this License,
in one of these ways:

    a) Convey the object code in, or embodied in, a physical product
    (including a physical distribution medium), accompanied by the
    Corresponding Source fixed on a durable physical medium
    customarily used for software interchange.

    b) Convey the object code in, or embodied in, a physical product
    (including a physical distribution medium), accompanied by a
    written offer, valid for at least three years and valid for as
    long as you offer spare parts or customer support for that product
    model, to give anyone who possesses the object code either (1) a
    copy of the Corresponding Source for all the software in the
    product that is covered by this License, on a durable physical
    medium customarily used for software interchange, for a price no
    more than your reasonable cost of physically performing this
    conveying of source, or (2) access to copy the
    Corresponding Source from a network server at no charge.

    c) Convey individual copies of the object code with a copy of the
    written offer to provide the Corresponding Source.  This
    alternative is allowed only occasionally and noncommercially, and
    only if you received the object code with such an offer, in accord
    with subsection 6b.

    d) Convey the object code by offering access from a designated
    place (gratis or for a charge), and offer equivalent access to the
    Corresponding Source in the same way through the same place at no
    further charge.  You need not require recipients to copy the
    Corresponding Source along with the object code.  If the place to
    copy the object code is a network server, the Corresponding Source
    may be on a different server (operated by you or a third party)
    that supports equivalent copying facilities, provided you maintain
    _clear directions next to the object code saying where to find the
    Corresponding Source.  Regardless of what server hosts the
    Corresponding Source, you remain obligated to ensure that it is
    available for as long as needed to satisfy these requirements.

    e) Convey the object code using peer-to-peer transmission, provided
    you inform other peers where the object code and Corresponding
    Source of the work are being offered to the general public at no
    charge under subsection 6d.

  A separable portion of the object code, whose source code is excluded
from the Corresponding Source as a System Library, need not be
included in conveying the object code work.

  A "User Product" is either (1) a "consumer product", which means any
tangible personal property which is normally used for personal, family,
or household purposes, or (2) anything designed or sold for incorporation
into a dwelling.  In determining whether a product is a consumer product,
doubtful cases shall be resolved in favor of coverage.  For a particular
product received by a particular user, "normally used" refers to a
typical or common use of that class of product, regardless of the status
of the particular user or of the way in which the particular user
actually uses, or expects or is expected to use, the product.  A product
is a consumer product regardless of whether the product has substantial
commercial, industrial or non-consumer uses, unless such uses represent
the only significant mode of use of the product.

  "Installation Information" for a User Product means any methods,
procedures, authorization keys, or other information required to install
and execute modified versions of a covered work in that User Product from
a modified version of its Corresponding Source.  The information must
suffice to ensure that the continued functioning of the modified object
code is in no case prevented or interfered with solely because
modification has been made.

  If you convey an object code work under this section in, or with, or
specifically for use in, a User Product, and the conveying occurs as
part of a transaction in which the right of possession and use of the
User Product is transferred to the recipient in perpetuity or for a
fixed term (regardless of how the transaction is characterized), the
Corresponding Source conveyed under this section must be accompanied
by the Installation Information.  But this requirement does not apply
if neither you nor any third party retains the ability to install
modified object code on the User Product (for example, the work has
been installed in ROM).

  The requirement to provide Installation Information does not include a
requirement to continue to provide support service, warranty, or updates
for a work that has been modified or installed by the recipient, or for
the User Product in which it has been modified or installed.  Access to a
network may be denied when the modification itself materially and
adversely affects the operation of the network or violates the rules and
protocols for communication across the network.

  Corresponding Source conveyed, and Installation Information provided,
in accord with this section must be in a format that is publicly
documented (and with an implementation available to the public in
source code form), and must require no special password or key for
unpacking, reading or copying.

  7. Additional Terms.

  "Additional permissions" are terms that supplement the terms of this
License by making exceptions from one or more of its conditions.
Additional permissions that are applicable to the entire Program shall
be treated as though they were included in this License, to the extent
that they are valid under applicable law.  If additional permissions
apply only to part of the Program, that part may be used separately
under those permissions, but the entire Program remains governed by
this License without regard to the additional permissions.

  When you convey a copy of a covered work, you may at your option
remove any additional permissions from that copy, or from any part of
it.  (Additional permissions may be written to require their own
removal in certain cases when you modify the work.)  You may place
additional permissions on material, added by you to a covered work,
for which you have or can give appropriate copyright permission.

  Notwithstanding any other provision of this License, for material you
add to a covered work, you may (if authorized by the copyright holders of
that material) supplement the terms of this License with terms:

    a) Disclaiming warranty or limiting liability differently from the
    terms of sections 15 and 16 of this License; or

    b) Requiring preservation of specified reasonable legal notices or
    author attributions in that material or in the Appropriate Legal
    Notices displayed by works containing it; or

    c) Prohibiting misrepresentation of the origin of that material, or
    requiring that modified versions of such material be marked in
    reasonable ways as different from the original version; or

    d) Limiting the use for publicity purposes of names of licensors or
    authors of the material; or

    e) Declining to grant rights under trademark law for use of some
    trade names, trademarks, or service marks; or

    f) Requiring indemnification of licensors and authors of that
    material by anyone who conveys the material (or modified versions of
    it) with contractual assumptions of liability to the recipient, for
    any liability that these contractual assumptions directly impose on
    those licensors and authors.

  All other non-permissive additional terms are considered "further
restrictions" within the meaning of section 10.  If the Program as you
received it, or any part of it, contains a notice stating that it is
governed by this License along with a term that is a further
restriction, you may remove that term.  If a license document contains
a further restriction but permits relicensing or conveying under this
License, you may add to a covered work material governed by the terms
of that license document, provided that the further restriction does
not survive such relicensing or conveying.

  If you add terms to a covered work in accord with this section, you
must place, in the relevant source files, a statement of the
additional terms that apply to those files, or a notice indicating
where to find the applicable terms.

  Additional terms, permissive or non-permissive, may be stated in the
form of a separately written license, or stated as exceptions;
the above requirements apply either way.

  8. Termination.

  You may not propagate or modify a covered work except as expressly
provided under this License.  Any attempt otherwise to propagate or
modify it is void, and will automatically terminate your rights under
this License (including any patent licenses granted under the third
paragraph of section 11).

  However, if you cease all violation of this License, then your
license from a particular copyright holder is reinstated (a)
provisionally, unless and until the copyright holder explicitly and
finally terminates your license, and (b) permanently, if the copyright
holder fails to notify you of the violation by some reasonable means
prior to 60 days after the cessation.

  Moreover, your license from a particular copyright holder is
reinstated permanently if the copyright holder notifies you of the
violation by some reasonable means, this is the first time you have
received notice of violation of this License (for any work) from that
copyright holder, and you cure the violation prior to 30 days after
your receipt of the notice.

  Termination of your rights under this section does not terminate the
licenses of parties who have received copies or rights from you under
this License.  If your rights have been terminated and not permanently
reinstated, you do not qualify to receive new licenses for the same
material under section 10.

  9. Acceptance Not Required for Having Copies.

  You are not required to accept this License in order to receive or
run a copy of the Program.  Ancillary propagation of a covered work
occurring solely as a consequence of using peer-to-peer transmission
to receive a copy likewise does not require acceptance.  However,
nothing other than this License grants you permission to propagate or
modify any covered work.  These actions infringe copyright if you do
not accept this License.  Therefore, by modifying or propagating a
covered work, you indicate your acceptance of this License to do so.

  10. Automatic Licensing of Downstream Recipients.

  Each time you convey a covered work, the recipient automatically
receives a license from the original licensors, to run, modify and
propagate that work, subject to this License.  You are not responsible
for enforcing compliance by third parties with this License.

  An "entity transaction" is a transaction transferring control of an
organization, or substantially all assets of one, or subdividing an
organization, or merging organizations.  If propagation of a covered
work results from an entity transaction, each party to that
transaction who receives a copy of the work also receives whatever
licenses to the work the party's predecessor in interest had or could
give under the previous paragraph, plus a right to possession of the
Corresponding Source of the work from the predecessor in interest, if
the predecessor has it or can get it with reasonable efforts.

  You may not impose any further restrictions on the exercise of the
rights granted or affirmed under this License.  For example, you may
not impose a license fee, royalty, or other charge for exercise of
rights granted under this License, and you may not initiate litigation
(including a cross-claim or counterclaim in a lawsuit) alleging that
any patent claim is infringed by making, using, selling, offering for
sale, or importing the Program or any portion of it.

  11. Patents.

  A "contributor" is a copyright holder who authorizes use under this
License of the Program or a work on which the Program is based.  The
work thus licensed is called the contributor's "contributor version".

  A contributor's "essential patent claims" are all patent claims
owned or controlled by the contributor, whether already acquired or
hereafter acquired, that would be infringed by some manner, permitted
by this License, of making, using, or selling its contributor version,
but do not include claims that would be infringed only as a
consequence of further modification of the contributor version.  For
purposes of this definition, "control" includes the right to grant
patent sublicenses in a manner consistent with the requirements of
this License.

  Each contributor grants you a non-exclusive, worldwide, royalty-free
patent license under the contributor's essential patent claims, to
make, use, sell, offer for sale, import and otherwise run, modify and
propagate the contents of its contributor version.

  In the following three paragraphs, a "patent license" is any express
agreement or commitment, however denominated, not to enforce a patent
(such as an express permission to practice a patent or covenant not to
sue for patent infringement).  To "grant" such a patent license to a
party means to make such an agreement or commitment not to enforce a
patent against the party.

  If you convey a covered work, knowingly relying on a patent license,
and the Corresponding Source of the work is not available for anyone
to copy, free of charge and under the terms of this License, through a
publicly available network server or other readily accessible means,
then you must either (1) cause the Corresponding Source to be so
available, or (2) arrange to deprive yourself of the benefit of the
patent license for this particular work, or (3) arrange, in a manner
consistent with the requirements of this License, to extend the patent
license to downstream recipients.  "Knowingly relying" means you have
actual knowledge that, but for the patent license, your conveying the
covered work in a country, or your recipient's use of the covered work
in a country, would infringe one or more identifiable patents in that
country that you have reason to believe are valid.

  If, pursuant to or in connection with a single transaction or
arrangement, you convey, or propagate by procuring conveyance of, a
covered work, and grant a patent license to some of the parties
receiving the covered work authorizing them to use, propagate, modify
or convey a specific copy of the covered work, then the patent license
you grant is automatically extended to all recipients of the covered
work and works based on it.

  A patent license is "discriminatory" if it does not include within
the scope of its coverage, prohibits the exercise of, or is
conditioned on the non-exercise of one or more of the rights that are
specifically granted under this License.  You may not convey a covered
work if you are a party to an arrangement with a third party that is
in the business of distributing software, under which you make payment
to the third party based on the extent of your activity of conveying
the work, and under which the third party grants, to any of the
parties who would receive the covered work from you, a discriminatory
patent license (a) in connection with copies of the covered work
conveyed by you (or copies made from those copies), or (b) primarily
for and in connection with specific products or compilations that
contain the covered work, unless you entered into that arrangement,
or that patent license was granted, prior to 28 March 2007.

  Nothing in this License shall be construed as excluding or limiting
any implied license or other defenses to infringement that may
otherwise be available to you under applicable patent law.

  12. No Surrender of Others' Freedom.

  If conditions are imposed on you (whether by court order, agreement or
otherwise) that contradict the conditions of this License, they do not
excuse you from the conditions of this License.  If you cannot convey a
covered work so as to satisfy simultaneously your obligations under this
License and any other pertinent obligations, then as a consequence you may
not convey it at all.  For example, if you agree to terms that obligate you
to collect a royalty for further conveying from those to whom you convey
the Program, the only way you could satisfy both those terms and this
License would be to refrain entirely from conveying the Program.

  13. Use with the GNU Affero General Public License.

  Notwithstanding any other provision of this License, you have
permission to link or combine any covered work with a work licensed
under version 3 of the GNU Affero General Public License into a single
combined work, and to convey the resulting work.  The terms of this
License will continue to apply to the part which is the covered work,
but the special requirements of the GNU Affero General Public License,
section 13, concerning interaction through a network will apply to the
combination as such.

  14. Revised Versions of this License.

  The Free Software Foundation may publish revised and/or new versions of
the GNU General Public License from time to time.  Such new versions will
be similar in spirit to the present version, but may differ in detail to
address new problems or concerns.

  Each version is given a distinguishing version number.  If the
Program specifies that a certain numbered version of the GNU General
Public License "or any later version" applies to it, you have the
option of following the terms and conditions either of that numbered
version or of any later version published by the Free Software
Foundation.  If the Program does not specify a version number of the
GNU General Public License, you may choose any version ever published
by the Free Software Foundation.

  If the Program specifies that a proxy can decide which future
versions of the GNU General Public License can be used, that proxy's
public statement of acceptance of a version permanently authorizes you
to choose that version for the Program.

  Later license versions may give you additional or different
permissions.  However, no additional obligations are imposed on any
author or copyright holder as a result of your choosing to follow a
later version.

  15. Disclaimer of Warranty.

  THERE IS NO WARRANTY FOR THE PROGRAM, TO THE EXTENT PERMITTED BY
APPLICABLE LAW.  EXCEPT WHEN OTHERWISE STATED IN WRITING THE COPYRIGHT
HOLDERS AND/OR OTHER PARTIES PROVIDE THE PROGRAM "AS IS" WITHOUT WARRANTY
OF ANY KIND, EITHER EXPRESSED OR IMPLIED, INCLUDING, BUT NOT LIMITED TO,
THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
PURPOSE.  THE ENTIRE RISK AS TO THE QUALITY AND PERFORMANCE OF THE PROGRAM
IS WITH YOU.  SHOULD THE PROGRAM PROVE DEFECTIVE, YOU ASSUME THE COST OF
ALL NECESSARY SERVICING, REPAIR OR CORRECTION.

  16. Limitation of Liability.

  IN NO EVENT UNLESS REQUIRED BY APPLICABLE LAW OR AGREED TO IN WRITING
WILL ANY COPYRIGHT HOLDER, OR ANY OTHER PARTY WHO MODIFIES AND/OR CONVEYS
THE PROGRAM AS PERMITTED ABOVE, BE LIABLE TO YOU FOR DAMAGES, INCLUDING ANY
GENERAL, SPECIAL, INCIDENTAL OR CONSEQUENTIAL DAMAGES ARISING OUT OF THE
USE OR INABILITY TO USE THE PROGRAM (INCLUDING BUT NOT LIMITED TO LOSS OF
DATA OR DATA BEING RENDERED INACCURATE OR LOSSES SUSTAINED BY YOU OR THIRD
PARTIES OR A FAILURE OF THE PROGRAM TO OPERATE WITH ANY OTHER PROGRAMS),
EVEN IF SUCH HOLDER OR OTHER PARTY HAS BEEN ADVISED OF THE POSSIBILITY OF
SUCH DAMAGES.

  17. Interpretation of Sections 15 and 16.

  If the disclaimer of warranty and limitation of liability provided
above cannot be given local legal effect according to their terms,
reviewing courts shall apply local law that most closely approximates
an absolute waiver of all civil liability in connection with the
Program, unless a warranty or assumption of liability accompanies a
copy of the Program in return for a fee.

                     END OF TERMS AND CONDITIONS

            How to Apply These Terms to Your New Programs

  If you develop a new program, and you want it to be of the greatest
possible use to the public, the best way to achieve this is to make it
free software which everyone can redistribute and change under these terms.

  To do so, attach the following notices to the program.  It is safest
to attach them to the start of each source file to most effectively
state the exclusion of warranty; and each file should have at least
the "copyright" line and a pointer to where the full notice is found.

    <one line to give the program's name and a brief idea of what it does.>
    Copyright (C) <year>  <name of author>

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see <http://www.gnu.org/licenses/>.

Also add information on how to contact you by electronic and paper mail.

  If the program does terminal interaction, make it output a short
notice like this when it starts in an interactive mode:

    <program>  Copyright (C) <year>  <name of author>
    This program comes with ABSOLUTELY NO WARRANTY; for details type `show w'.
    This is free software, and you are welcome to redistribute it
    under certain conditions; type `show c' for details.

The hypothetical commands `show w' and `show c' should show the appropriate
parts of the General Public License.  Of course, your program's commands
might be different; for a GUI interface, you would use an "about box".

  You should also get your employer (if you work as a programmer) or school,
if any, to sign a "copyright disclaimer" for the program, if necessary.
For more information on this, and how to apply and follow the GNU GPL, see
<http://www.gnu.org/licenses/>.

  The GNU General Public License does not permit incorporating your program
into proprietary programs.  If your program is a subroutine library, you
may consider it more useful to permit linking proprietary applications with
the library.  If this is what you want to do, use the GNU Lesser General
Public License instead of this License.  But first, please read
<http://www.gnu.org/philosophy/why-not-lgpl.html>.
```

</details>

### A15. MIT : libffi (liée statiquement dans cffi)

Source du texte : dépôt amont libffi, fichier LICENSE (version courante ; la version embarquée porte des années de copyright plus anciennes).

```text
libffi - Copyright (c) 1996-2026  Anthony Green, Red Hat, Inc and others.
See source files for details.

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
``Software''), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED ``AS IS'', WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

### A16. CC0-1.0 (option retenue) : implémentation de référence Argon2 (dans argon2-cffi-bindings)

Source du texte : archive source argon2-cffi-bindings 26.1.0, extras/libargon2/LICENSE (en-tête) et texte CC0 1.0 de la liste SPDX.

<details>
<summary>Afficher le texte (A16)</summary>

```text
Argon2 reference source code package - reference C implementations

Copyright 2015
Daniel Dinu, Dmitry Khovratovich, Jean-Philippe Aumasson, and Samuel Neves

You may use this work under the terms of a Creative Commons CC0 1.0 
License/Waiver or the Apache Public License 2.0, at your option. The terms of
these licenses can be found at:

- CC0 1.0 Universal : https://creativecommons.org/publicdomain/zero/1.0
- Apache 2.0        : https://www.apache.org/licenses/LICENSE-2.0


----

Creative Commons Legal Code

CC0 1.0 Universal

    CREATIVE COMMONS CORPORATION IS NOT A LAW FIRM AND DOES NOT PROVIDE
    LEGAL SERVICES. DISTRIBUTION OF THIS DOCUMENT DOES NOT CREATE AN
    ATTORNEY-CLIENT RELATIONSHIP. CREATIVE COMMONS PROVIDES THIS
    INFORMATION ON AN "AS-IS" BASIS. CREATIVE COMMONS MAKES NO WARRANTIES
    REGARDING THE USE OF THIS DOCUMENT OR THE INFORMATION OR WORKS
    PROVIDED HEREUNDER, AND DISCLAIMS LIABILITY FOR DAMAGES RESULTING FROM
    THE USE OF THIS DOCUMENT OR THE INFORMATION OR WORKS PROVIDED
    HEREUNDER.

Statement of Purpose

The laws of most jurisdictions throughout the world automatically confer
exclusive Copyright and Related Rights (defined below) upon the creator
and subsequent owner(s) (each and all, an "owner") of an original work of
authorship and/or a database (each, a "Work").

Certain owners wish to permanently relinquish those rights to a Work for
the purpose of contributing to a commons of creative, cultural and
scientific works ("Commons") that the public can reliably and without fear
of later claims of infringement build upon, modify, incorporate in other
works, reuse and redistribute as freely as possible in any form whatsoever
and for any purposes, including without limitation commercial purposes.
These owners may contribute to the Commons to promote the ideal of a free
culture and the further production of creative, cultural and scientific
works, or to gain reputation or greater distribution for their Work in
part through the use and efforts of others.

For these and/or other purposes and motivations, and without any
expectation of additional consideration or compensation, the person
associating CC0 with a Work (the "Affirmer"), to the extent that he or she
is an owner of Copyright and Related Rights in the Work, voluntarily
elects to apply CC0 to the Work and publicly distribute the Work under its
terms, with knowledge of his or her Copyright and Related Rights in the
Work and the meaning and intended legal effect of CC0 on those rights.

1. Copyright and Related Rights. A Work made available under CC0 may be
protected by copyright and related or neighboring rights ("Copyright and
Related Rights"). Copyright and Related Rights include, but are not
limited to, the following:

  i. the right to reproduce, adapt, distribute, perform, display,
     communicate, and translate a Work;
 ii. moral rights retained by the original author(s) and/or performer(s);
iii. publicity and privacy rights pertaining to a person's image or
     likeness depicted in a Work;
 iv. rights protecting against unfair competition in regards to a Work,
     subject to the limitations in paragraph 4(a), below;
  v. rights protecting the extraction, dissemination, use and reuse of data
     in a Work;
 vi. database rights (such as those arising under Directive 96/9/EC of the
     European Parliament and of the Council of 11 March 1996 on the legal
     protection of databases, and under any national implementation
     thereof, including any amended or successor version of such
     directive); and
vii. other similar, equivalent or corresponding rights throughout the
     world based on applicable law or treaty, and any national
     implementations thereof.

2. Waiver. To the greatest extent permitted by, but not in contravention
of, applicable law, Affirmer hereby overtly, fully, permanently,
irrevocably and unconditionally waives, abandons, and surrenders all of
Affirmer's Copyright and Related Rights and associated claims and causes
of action, whether now known or unknown (including existing as well as
future claims and causes of action), in the Work (i) in all territories
worldwide, (ii) for the maximum duration provided by applicable law or
treaty (including future time extensions), (iii) in any current or future
medium and for any number of copies, and (iv) for any purpose whatsoever,
including without limitation commercial, advertising or promotional
purposes (the "Waiver"). Affirmer makes the Waiver for the benefit of each
member of the public at large and to the detriment of Affirmer's heirs and
successors, fully intending that such Waiver shall not be subject to
revocation, rescission, cancellation, termination, or any other legal or
equitable action to disrupt the quiet enjoyment of the Work by the public
as contemplated by Affirmer's express Statement of Purpose.

3. Public License Fallback. Should any part of the Waiver for any reason
be judged legally invalid or ineffective under applicable law, then the
Waiver shall be preserved to the maximum extent permitted taking into
account Affirmer's express Statement of Purpose. In addition, to the
extent the Waiver is so judged Affirmer hereby grants to each affected
person a royalty-free, non transferable, non sublicensable, non exclusive,
irrevocable and unconditional license to exercise Affirmer's Copyright and
Related Rights in the Work (i) in all territories worldwide, (ii) for the
maximum duration provided by applicable law or treaty (including future
time extensions), (iii) in any current or future medium and for any number
of copies, and (iv) for any purpose whatsoever, including without
limitation commercial, advertising or promotional purposes (the
"License"). The License shall be deemed effective as of the date CC0 was
applied by Affirmer to the Work. Should any part of the License for any
reason be judged legally invalid or ineffective under applicable law, such
partial invalidity or ineffectiveness shall not invalidate the remainder
of the License, and in such case Affirmer hereby affirms that he or she
will not (i) exercise any of his or her remaining Copyright and Related
Rights in the Work or (ii) assert any associated claims and causes of
action with respect to the Work, in either case contrary to Affirmer's
express Statement of Purpose.

4. Limitations and Disclaimers.

 a. No trademark or patent rights held by Affirmer are waived, abandoned,
    surrendered, licensed or otherwise affected by this document.
 b. Affirmer offers the Work as-is and makes no representations or
    warranties of any kind concerning the Work, express, implied,
    statutory or otherwise, including without limitation warranties of
    title, merchantability, fitness for a particular purpose, non
    infringement, or the absence of latent or other defects, accuracy, or
    the present or absence of errors, whether or not discoverable, all to
    the greatest extent permissible under applicable law.
 c. Affirmer disclaims responsibility for clearing rights of other persons
    that may apply to the Work or any use thereof, including without
    limitation any person's Copyright and Related Rights in the Work.
    Further, Affirmer disclaims responsibility for obtaining any necessary
    consents, permissions or other rights required for any use of the
    Work.
 d. Affirmer understands and acknowledges that Creative Commons is not a
    party to this document and has no duty or obligation with respect to
    this CC0 or use of the Work.
```

</details>

### A17. MIT : SecLists (listes de mots de passe divulgués, dont sont tirées les empreintes de `accounts/donnees/`)

Source du texte : dépôt SecLists de Daniel Miessler, fichier `LICENSE`.

```text
MIT License

Copyright (c) 2018 Daniel Miessler

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### A18. Apache-2.0 : Wycheproof (signatures RSA connues de `accounts/tests/vecteurs/`)

Source du texte : dépôt C2SP/wycheproof, fichier `LICENSE`.

<details>
<summary>Afficher le texte (A18)</summary>

```text
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.

   END OF TERMS AND CONDITIONS

   APPENDIX: How to apply the Apache License to your work.

      To apply the Apache License to your work, attach the following
      boilerplate notice, with the fields enclosed by brackets "[]"
      replaced with your own identifying information. (Don't include
      the brackets!)  The text should be enclosed in the appropriate
      comment syntax for the file format. We also recommend that a
      file or class name and description of purpose be included on the
      same "printed page" as the copyright notice for easier
      identification within third-party archives.

   Copyright [yyyy] [name of copyright owner]

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.
```

</details>
