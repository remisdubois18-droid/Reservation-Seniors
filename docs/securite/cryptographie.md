# Code cryptographique écrit à la main : tests et option d'une bibliothèque reconnue

Activités Seniors n'utilise que la bibliothèque standard de Python pour sa cryptographie, comme Rendevo (socle
commun, voir `socle-commun-rendevo.md`). Deux morceaux sont écrits à la main :

| Morceau | Fichier | Ce qu'il fait |
| --- | --- | --- |
| Vérification du jeton Microsoft | `accounts/oidc.py` (`verifier_jeton`, `verifier_signature_rs256`, `_decouverte`, `_cle_de_signature`) | Lecture du jeton (base64, JSON), signature RS256 (RSA PKCS#1 v1.5 avec SHA-256), clés publiées par Microsoft, revendications. |
| Chiffrement du secret de double authentification | `core/chiffrement.py` | Chiffrement « chiffrer puis authentifier » construit sur HMAC-SHA256 (flux pseudo-aléatoire, étiquette d'intégrité). |

Le reste (HMAC, SHA-256, tirage aléatoire, TLS) vient de la bibliothèque standard : `hmac`, `hashlib`, `secrets`,
`ssl`.

## Comment ce code est vérifié (constat COD-04 de l'audit du 21 décembre 2026)

- **Chaque refus** de la vérification du jeton et du document de découverte a son test, qui vérifie aussi le nom de
  la vérification qui refuse : `accounts/tests/test_oidc_refus.py` (jeton mal formé, base64 non strict, algorithme,
  clé inconnue et rechargement des clés au plus une fois par minute, signature de mauvaise longueur ou modifiée,
  `exp` ou `iat` absents, `nbf` dans le futur, `iat` trop ancien, `oid` absent, émetteur différent, point d'accès
  qui n'est pas en https sur l'hôte de l'émetteur, redirections jamais suivies, tentative expirée, réponses du
  fournisseur). S'y ajoutent `accounts/tests/test_oidc_controles_rendevo.py` et
  `accounts/tests/test_annuaire_microsoft.py`. Couverture de `accounts/oidc.py` : 99 % des lignes et des
  embranchements ; les lignes restantes sont des garde-fous qu'aucune entrée ne peut atteindre.
- **Jeu de signatures RSA connu** : les 518 cas Wycheproof de RSA PKCS#1 v1.5 avec SHA-256 (clés de 2048 et
  3072 bits : 17 signatures valables, 499 falsifications, dont les attaques de Bleichenbacher avec un exposant 3).
  Fichier `accounts/tests/vecteurs/wycheproof_rsa_pkcs1_sha256.json` (forme compacte des fichiers
  `testvectors_v1/rsa_signature_2048_sha256_test.json` et `rsa_signature_3072_sha256_test.json` du projet
  Wycheproof, licence Apache 2.0, avec leurs empreintes SHA-256). Les 2 cas « acceptables » (paramètre NULL absent
  du DigestInfo) sont refusés : l'encodage complet attendu est comparé à l'identique, ce qui est plus strict.
- **Chiffrement** : `core/tests/test_chiffrement.py` fige la construction avec des valeurs connues (clé et nonce
  fixés), la refait pas à pas indépendamment, et vérifie chaque refus (format, base64, longueur, chaque partie
  altérée, autre contexte, autre clé).

## Option : une bibliothèque reconnue

Remplacer ce code par une bibliothèque largement relue réduirait le code à maintenir et le risque d'une erreur
subtile. Cette option n'est **pas** retenue pour l'instant ; elle est décrite ici pour que la DSI puisse la décider.
Elle doit être faite en même temps dans Rendevo, qui partage ce socle.

| Bibliothèque | Ce qu'elle remplacerait | Remarques |
| --- | --- | --- |
| `cryptography` (PyCA) | La vérification RSA (`verifier_signature_rs256`) et le chiffrement (AES-GCM à la place de la construction HMAC). | Socle des deux suivantes. Paquet compilé (roues manylinux, compatibles avec l'installation sans Internet du kit). Les revendications du jeton restent vérifiées par notre code. |
| `PyJWT` (avec `cryptography`) | Lecture du jeton, signature, `exp`, `nbf`, `iat`, `iss`, `aud`. | `exp`, `iat` et `nbf` ne sont vérifiés que s'ils sont présents : il faut les exiger (`options={"require": [...]}`). Les contrôles propres à Microsoft (`tid`, `ver`, `acct`, `idp`, `oid`, `azp`, `nonce`, en-têtes interdits) restent à notre charge. |
| `joserfc` (auteur d'Authlib, avec `cryptography`) | Lecture du jeton, signature, jeu de clés publiées (`KeySet`), revendications (`JWTClaimsRegistry`). | Pas de client HTTP : le téléchargement des clés, le cache et le rechargement au plus une fois par minute restent les nôtres. |

**Ce qui ne change pas**, quelle que soit la bibliothèque : réglages (locataire, émetteur), découverte et ses
contrôles, échanges HTTPS bornés vers le seul hôte de l'émetteur, état et nonce de la tentative, dispense du code
(`auth_time`, `amr`), comptes invités. Les tests actuels restent valables tels quels : ils décrivent le comportement
attendu et serviraient à vérifier le remplacement.

**Coût estimé** : 2 à 3 jours pour les deux solutions (dépendances avec leurs empreintes dans `requirements.txt`,
`THIRD-PARTY-NOTICES.md`, inventaire CycloneDX), plus, pour le chiffrement, un nouveau format `t2` lu à côté de `t1`
et une commande de rechiffrement, pour qu'aucun agent n'ait à réinstaller son téléphone. Chaque nouvelle version de
ces bibliothèques serait ensuite à suivre (`pip-audit` le signale déjà dans l'intégration continue).
