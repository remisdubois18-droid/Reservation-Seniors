"""Compte Microsoft de la collectivité (OpenID Connect, Entra ID) : le SEUL fichier qui parle au fournisseur.

Conception reprise de Rendevo (accounts/oidc.py), dont les contrôles sont repris ici (constat COD-02
de l'audit du 21 décembre 2026) :
- bibliothèque standard uniquement (aucune dépendance de plus) ;
- aucune lecture ni écriture en base, aucun journal de l'application : on renvoie un `Resultat`. Retrouver le
  compte, journaliser et connecter est le travail de accounts/views.py. Seule la cause technique d'une panne
  (classe et message de l'exception, sans secret ni jeton) est écrite dans le journal du serveur, « seniors.auth »
  (constat COD-07) ;
- `echanger` ne lève jamais d'exception ; tout ce qui n'est pas prévu est un refus ;
- flux « code d'autorisation » avec PKCE (S256), `state` et `nonce` à usage unique gardés en session ;
- réglages vérifiés : émetteur propre au locataire de la collectivité, jamais les adresses communes ni le locataire
  des comptes Microsoft personnels ;
- jeton d'identité vérifié entièrement : signature RS256 avec une clé de signature publiée par le fournisseur (aucun
  en-tête qui désignerait une autre clé), émetteur, audience, azp, dates, nonce, locataire, version 2.0, compte
  membre (ni invité ni personnel : « acct » et « idp »). L'identifiant retenu est « oid » (immuable, un GUID),
  jamais l'adresse e-mail ;
- dispense du code de l'application (SENIORS_OIDC_TRUST_MFA) : Microsoft doit redemander le mot de passe et sa
  double authentification (prompt=login, max_age), et le jeton doit le prouver (« amr » contient « mfa », et
  « auth_time » date de cette tentative). Sinon, le code de l'application est demandé ;
- HTTPS seulement, TLS 1.2 au moins, certificat vérifié, tous les échanges avec l'hôte de l'émetteur, aucune
  redirection suivie, délais et tailles bornés ; clés de signature rechargées au plus une fois par minute.
"""

import base64
import binascii
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from django.conf import settings
from django.urls import reverse
from django.views.decorators.debug import sensitive_variables

from core.logs import noter_panne

DELAI = 5
TAILLE_MAX = 1_000_000
TAILLE_MAX_JETON = 16_000
TAILLE_MAX_CODE = 8_000
TAILLE_MAX_CA = 1_000_000
DECALAGE_HORLOGE = 120
AGE_MAX_JETON = 600
DUREE_TENTATIVE = 600
CACHE_SECONDES = 3600
RECHARGEMENT_CLES_SECONDES = 60
CLES_MAX = 100
RSA_BITS_MIN = 2048
RSA_BITS_MAX = 8192
EXPOSANT_RSA = 65537
SCOPES = "openid profile email"
HOTE_ENTRA = "login.microsoftonline.com"
# Locataire « comptes Microsoft personnels » d'Entra ID : jamais accepté.
LOCATAIRE_COMPTES_PERSONNELS = "9188040d-6c67-4c5b-b112-36a304b66dad"
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")
# En-têtes qui désigneraient une autre clé que celles publiées, ou une extension critique inconnue.
ENTETES_INTERDITS = ("crit", "jku", "jwk", "x5u", "x5c")

_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_B64URL = re.compile(r"[A-Za-z0-9_-]*")
_HOTE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")
_CLIENT_ID = re.compile(r"[\x21-\x7e]{1,200}")
# Hôtes acceptés en http pour l'adresse de retour (développement, tests) : partout ailleurs, https.
_HOTES_LOCAUX = ("localhost", "127.0.0.1", "testserver")

OK = "ok"
INDISPONIBLE = "indisponible"
MAL_CONFIGURE = "mal_configure"
REFUSE = "refuse"
JETON_INVALIDE = "jeton_invalide"


@dataclass(frozen=True)
class Resultat:
    """`mfa` : vrai seulement si SENIORS_OIDC_TRUST_MFA est réglé ET que le jeton prouve une double authentification
    Microsoft faite pendant cette tentative. Faux par défaut : le code de l'application est alors demandé."""

    statut: str
    identifiant: str = ""
    nom: str = ""
    email: str = ""
    mfa: bool = False
    detail: str = ""


class JetonInvalide(ValueError):
    """Jeton d'identité refusé par une vérification ; le message est le nom court de la vérification."""


class FournisseurIncoherent(Exception):
    """Document de découverte ou clés du fournisseur incohérents avec les réglages."""


# --- Réglages ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Config:
    emetteur: str  # sans barre finale : tel que dans le jeton et le document de découverte
    hote: str
    port: int
    client_id: str
    locataire: str


def _texte(nom):
    valeur = getattr(settings, nom, "")
    return valeur if isinstance(valeur, str) else ""


def _caracteres_de_controle(texte):
    return any(unicodedata.category(c) == "Cc" for c in texte)


def _parties_https(url):
    """(hôte en minuscules, port) d'une adresse https sans identifiants ni fragment ; None sinon."""
    if not isinstance(url, str) or len(url) > 2000 or _caracteres_de_controle(url) or " " in url:
        return None
    try:
        parties = urllib.parse.urlsplit(url)
        port = parties.port or 443
    except ValueError:
        return None
    hote = (parties.hostname or "").lower()
    if parties.scheme != "https" or parties.username is not None or parties.password is not None:
        return None
    if parties.fragment or not _HOTE.fullmatch(hote) or "{" in url or "}" in url:
        return None
    return hote, port


def _lire_config():
    """(configuration, problèmes). Les problèmes sont des phrases pour l'exploitant, jamais un secret."""
    problemes = []
    emetteur = _texte("SENIORS_OIDC_ISSUER").strip().rstrip("/")
    parties = _parties_https(emetteur)
    if parties is None or urllib.parse.urlsplit(emetteur).query:
        problemes.append(
            "SENIORS_OIDC_ISSUER doit être une adresse https sans paramètre : "
            "https://login.microsoftonline.com/<ID du locataire>/v2.0"
        )
        parties = ("", 443)
    hote, port = parties
    client_id = _texte("SENIORS_OIDC_CLIENT_ID").strip()
    if not _CLIENT_ID.fullmatch(client_id):
        problemes.append("SENIORS_OIDC_CLIENT_ID est vide ou contient des caractères interdits")
    secret = _texte("SENIORS_OIDC_CLIENT_SECRET")
    if not secret or _caracteres_de_controle(secret) or secret != secret.strip():
        problemes.append("SENIORS_OIDC_CLIENT_SECRET est vide ou contient des espaces ou des caractères de contrôle")
    locataire = _texte("SENIORS_OIDC_TENANT_ID").strip().lower()
    if not _GUID.fullmatch(locataire):
        problemes.append(
            "SENIORS_OIDC_TENANT_ID est obligatoire, de la forme 00000000-0000-0000-0000-000000000000 "
            "(seul le locataire de la collectivité est accepté)"
        )
    elif locataire == LOCATAIRE_COMPTES_PERSONNELS:
        problemes.append("Le locataire des comptes Microsoft personnels ne peut pas être utilisé")
    elif hote == HOTE_ENTRA and urllib.parse.urlsplit(emetteur).path != f"/{locataire}/v2.0":
        problemes.append(
            "SENIORS_OIDC_ISSUER doit être l'adresse propre au locataire : "
            "https://login.microsoftonline.com/<SENIORS_OIDC_TENANT_ID>/v2.0"
        )
    fichier_ca = _texte("SENIORS_OIDC_CA_FILE").strip()
    if fichier_ca:
        try:
            if not 0 < os.path.getsize(fichier_ca) <= TAILLE_MAX_CA:
                raise ValueError
            ssl.create_default_context(cafile=fichier_ca)
        except (OSError, ssl.SSLError, ValueError):
            problemes.append("SENIORS_OIDC_CA_FILE est illisible ou ne contient pas de certificat d'autorité (PEM)")
    try:
        site = urllib.parse.urlsplit(_texte("SENIORS_SITE_URL"))
        hote_site = site.hostname or ""
    except ValueError:
        site, hote_site = None, ""
    if site is None or (site.scheme != "https" and not (site.scheme == "http" and hote_site in _HOTES_LOCAUX)):
        problemes.append("SENIORS_SITE_URL doit commencer par https:// : c'est la base de l'adresse de retour")
    return _Config(emetteur, hote, port, client_id, locataire), problemes


def problemes_config():
    if not _texte("SENIORS_OIDC_ISSUER").strip():
        return ["SENIORS_OIDC_ISSUER vide"]
    return _lire_config()[1]


def est_active():
    return bool(_texte("SENIORS_OIDC_ISSUER").strip()) and not problemes_config()


def emetteur_configure():
    """Émetteur tel que comparé au jeton et au paramètre « iss » du retour (RFC 9207)."""
    return _lire_config()[0].emetteur


def _config_utilisable():
    config, problemes = _lire_config()
    if problemes:
        raise FournisseurIncoherent("config")
    return config


def _dispense_reglee():
    return bool(getattr(settings, "SENIORS_OIDC_TRUST_MFA", False))


# --- Échanges HTTP (remplacés dans les tests) ---------------------------------------------------


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _contexte_tls():
    """TLS 1.2 au moins, certificat et nom d'hôte vérifiés (magasin du système, ou SENIORS_OIDC_CA_FILE)."""
    contexte = ssl.create_default_context(cafile=_texte("SENIORS_OIDC_CA_FILE").strip() or None)
    contexte.minimum_version = ssl.TLSVersion.TLSv1_2
    contexte.check_hostname = True
    contexte.verify_mode = ssl.CERT_REQUIRED
    return contexte


def _ouvreur():
    return urllib.request.build_opener(_SansRedirection(), urllib.request.HTTPSHandler(context=_contexte_tls()))


def _lire(requete):
    config = _lire_config()[0]
    if _parties_https(requete.full_url) != (config.hote, config.port):
        raise ValueError("HTTPS vers l'hôte de l'émetteur obligatoire")
    with _ouvreur().open(requete, timeout=DELAI) as reponse:  # noqa: S310 — https vérifié ci-dessus
        corps = reponse.read(TAILLE_MAX + 1)
    if len(corps) > TAILLE_MAX:
        raise ValueError("réponse trop grande")
    return json.loads(corps)


def http_get_json(url):
    return _lire(urllib.request.Request(url, headers={"Accept": "application/json"}))  # noqa: S310


@sensitive_variables("donnees", "corps")
def http_post_form(url, donnees):
    corps = urllib.parse.urlencode(donnees).encode("ascii")
    requete = urllib.request.Request(  # noqa: S310
        url, data=corps, headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    )
    try:
        return _lire(requete)
    except urllib.error.HTTPError as erreur:
        if erreur.code in (400, 401):
            try:
                return json.loads(erreur.read(TAILLE_MAX))
            except ValueError:
                return {"error": "invalid_response"}
        raise


# --- Découverte et clés ----------------------------------------------------------------------------

_cache = {}
_verrou = threading.Lock()


def _horloge():
    """Horloge monotone (remplacée par les tests pour simuler le temps qui passe)."""
    return time.monotonic()


def reset_state():
    with _verrou:
        _cache.clear()


def _decouverte(config):
    """Document de découverte vérifié : même émetteur, points d'accès https sur l'hôte de l'émetteur, PKCE S256."""
    with _verrou:
        entree = _cache.get("decouverte")
    if entree and entree[1] == config.emetteur and _horloge() - entree[0] < CACHE_SECONDES:
        return entree[2]
    doc = http_get_json(config.emetteur + "/.well-known/openid-configuration")
    if not isinstance(doc, dict) or doc.get("issuer") != config.emetteur:
        raise FournisseurIncoherent("emetteur")
    for cle in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if _parties_https(doc.get(cle)) != (config.hote, config.port):
            raise FournisseurIncoherent("point_acces")
    methodes = doc.get("code_challenge_methods_supported")
    if isinstance(methodes, list) and "S256" not in methodes:
        raise FournisseurIncoherent("pkce")
    with _verrou:
        _cache["decouverte"] = (_horloge(), config.emetteur, doc)
    return doc


def _cle_rsa(jwk):
    """(n, e) d'une clé publiée utilisable pour vérifier une signature RS256, ou None."""
    if not isinstance(jwk, dict) or jwk.get("kty") != "RSA":
        return None
    if jwk.get("use", "sig") != "sig" or jwk.get("alg", "RS256") != "RS256":
        return None
    operations = jwk.get("key_ops")
    if operations is not None and (not isinstance(operations, list) or "verify" not in operations):
        return None
    try:
        n = int.from_bytes(_b64(jwk.get("n")), "big")
        e = int.from_bytes(_b64(jwk.get("e")), "big")
    except JetonInvalide:
        return None
    if not RSA_BITS_MIN <= n.bit_length() <= RSA_BITS_MAX or n % 2 == 0 or e != EXPOSANT_RSA:
        return None
    return n, e


def _cle_de_signature(doc, kid):
    """Clé (n, e) publiée pour ce `kid`. Clé inconnue : les clés sont rechargées (rotation), au plus une fois par
    minute ; toujours inconnue ensuite = refus."""
    uri = doc["jwks_uri"]
    with _verrou:
        entree = _cache.get("cles")
    fraiche = entree is not None and entree[1] == uri and _horloge() - entree[0] < CACHE_SECONDES
    if fraiche and kid in entree[2]:
        return entree[2][kid]
    if fraiche and _horloge() - entree[0] < RECHARGEMENT_CLES_SECONDES:
        raise JetonInvalide("kid")
    reponse = http_get_json(uri)
    publiees = reponse.get("keys") if isinstance(reponse, dict) else None
    if not isinstance(publiees, list):
        raise FournisseurIncoherent("cles")
    cles = {}
    for jwk in publiees[:CLES_MAX]:
        cle = _cle_rsa(jwk)
        if cle is not None and isinstance(jwk.get("kid"), str) and jwk["kid"]:
            cles[jwk["kid"]] = cle
    with _verrou:
        _cache["cles"] = (_horloge(), uri, cles)
    if kid not in cles:
        raise JetonInvalide("kid")
    return cles[kid]


# --- Départ vers le fournisseur ------------------------------------------------------------------


def redirect_uri():
    return settings.SENIORS_SITE_URL + reverse("accounts:oidc_retour")


def nouvelle_tentative():
    verifieur = secrets.token_urlsafe(48)
    return {
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "verifieur": verifieur,
        "debut": int(time.time()),
    }


def adresse_autorisation(tentative):
    """Adresse de la page de connexion Microsoft, ou None si le fournisseur est injoignable ou incohérent."""
    try:
        config = _config_utilisable()
        doc = _decouverte(config)
    except Exception as erreur:  # noqa: BLE001 — refus fermé
        _panne("départ", erreur)
        return None
    defi = base64.urlsafe_b64encode(hashlib.sha256(tentative["verifieur"].encode("ascii")).digest()).rstrip(b"=")
    parametres = {
        "client_id": config.client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri(),
        "scope": SCOPES,
        "state": tentative["state"],
        "nonce": tentative["nonce"],
        "code_challenge": defi.decode("ascii"),
        "code_challenge_method": "S256",
        "response_mode": "query",
        # Tablette ou poste partagé : Microsoft demande quel compte utiliser au lieu de reprendre en silence la
        # session du collègue précédent.
        "prompt": "select_account",
    }
    if _dispense_reglee():
        # La double authentification Microsoft remplacera celle de l'application : elle doit être faite maintenant,
        # pas reprise d'une session Microsoft déjà ouverte. Vérifié au retour dans « auth_time » (_preuve_mfa).
        parametres["prompt"] = "login"
        parametres["max_age"] = str(AGE_MAX_JETON)
    separateur = "&" if urllib.parse.urlsplit(doc["authorization_endpoint"]).query else "?"
    return doc["authorization_endpoint"] + separateur + urllib.parse.urlencode(parametres)


# --- Retour : échange du code et vérification du jeton ------------------------------------------


def _b64(texte):
    """base64 « url » sans remplissage (RFC 7515) ; tout autre caractère est un refus."""
    if not isinstance(texte, str) or not _B64URL.fullmatch(texte) or len(texte) % 4 == 1:
        raise JetonInvalide("format")
    try:
        return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))
    except (binascii.Error, ValueError) as erreur:
        raise JetonInvalide("format") from erreur


def _objet_json(texte):
    try:
        valeur = json.loads(_b64(texte))
    except (ValueError, UnicodeDecodeError) as erreur:
        raise JetonInvalide("format") from erreur
    if not isinstance(valeur, dict):
        raise JetonInvalide("format")
    return valeur


def _est_nombre(valeur):
    """Nombre fini : ni booléen, ni NaN ni infini (que json.loads accepte)."""
    return isinstance(valeur, int | float) and not isinstance(valeur, bool) and math.isfinite(valeur)


def verifier_signature_rs256(message, signature, n, e):
    """Vérification RSASSA-PKCS1-v1_5 avec SHA-256 (RFC 8017, section 8.2.2) : comparaison de l'encodage COMPLET
    attendu, jamais une analyse de la structure (falsifications de Bleichenbacher, 2006)."""
    if not (isinstance(n, int) and isinstance(e, int) and isinstance(message, bytes) and isinstance(signature, bytes)):
        return False
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    remplissage = k - len(t) - 3
    if remplissage < 8:
        return False
    attendu = b"\x00\x01" + b"\xff" * remplissage + b"\x00" + t
    return hmac.compare_digest(em, attendu)


def verifier_jeton(jeton, nonce, maintenant=None):
    """Revendications du jeton d'identité si tout est valable, sinon JetonInvalide (nom de la vérification)."""
    maintenant = time.time() if maintenant is None else maintenant
    if not isinstance(jeton, str) or len(jeton) > TAILLE_MAX_JETON or jeton.count(".") != 2:
        raise JetonInvalide("format")
    entete_b64, charge_b64, signature_b64 = jeton.split(".")
    entete = _objet_json(entete_b64)
    charge = _objet_json(charge_b64)
    signature = _b64(signature_b64)
    # Seul RS256 : ni « none », ni HS256 (qui utiliserait la clé publique comme secret partagé).
    if entete.get("alg") != "RS256":
        raise JetonInvalide("alg")
    if any(nom in entete for nom in ENTETES_INTERDITS):
        raise JetonInvalide("entete")
    kid = entete.get("kid")
    if not isinstance(kid, str) or not kid:
        raise JetonInvalide("kid")
    config = _config_utilisable()
    n, e = _cle_de_signature(_decouverte(config), kid)
    if not verifier_signature_rs256(f"{entete_b64}.{charge_b64}".encode("ascii"), signature, n, e):
        raise JetonInvalide("signature")
    _verifier_revendications(config, charge, nonce, maintenant)
    return charge


def _verifier_revendications(config, charge, nonce, maintenant):
    if charge.get("iss") != config.emetteur:
        raise JetonInvalide("iss")
    aud = charge.get("aud")
    if aud != config.client_id and aud != [config.client_id]:
        raise JetonInvalide("aud")
    if "azp" in charge and charge["azp"] != config.client_id:
        raise JetonInvalide("azp")
    exp, iat, nbf = charge.get("exp"), charge.get("iat"), charge.get("nbf", 0)
    if not _est_nombre(exp) or exp < maintenant - DECALAGE_HORLOGE:
        raise JetonInvalide("exp")
    if not _est_nombre(nbf) or nbf > maintenant + DECALAGE_HORLOGE:
        raise JetonInvalide("nbf")
    if not _est_nombre(iat) or not (
        maintenant - AGE_MAX_JETON - DECALAGE_HORLOGE <= iat <= maintenant + DECALAGE_HORLOGE
    ):
        raise JetonInvalide("iat")
    recu = charge.get("nonce")
    if not isinstance(nonce, str) or not nonce or not isinstance(recu, str):
        raise JetonInvalide("nonce")
    if not hmac.compare_digest(recu.encode(), nonce.encode()):
        raise JetonInvalide("nonce")
    tid = charge.get("tid")
    if not isinstance(tid, str) or tid.lower() != config.locataire:
        raise JetonInvalide("tid")
    if charge.get("ver") != "2.0":
        raise JetonInvalide("ver")
    # Compte invité (authentifié par un autre locataire) ou compte personnel : « idp » désigne un autre fournisseur.
    # Pour un membre, il est absent ou désigne le locataire lui-même (forme v2 ou v1).
    idp = charge.get("idp")
    if idp is not None and idp not in (config.emetteur, f"https://sts.windows.net/{config.locataire}/"):
        raise JetonInvalide("invite")
    # « acct » (revendication facultative à ajouter dans l'inscription de l'application) : 0 pour un membre, 1 pour
    # un invité. Exigée : « idp » n'est pas garanti dans un jeton v2, rien d'autre ne prouve qu'un compte est membre.
    acct = charge.get("acct")
    if not _est_nombre(acct) or acct != 0:
        raise JetonInvalide("acct")
    oid = charge.get("oid")
    if not isinstance(oid, str) or not _GUID.fullmatch(oid.lower()):
        raise JetonInvalide("oid")


def _preuve_mfa(charge, tentative, maintenant=None):
    """Le jeton prouve-t-il une double authentification Microsoft faite pendant CETTE tentative ?

    Faux si SENIORS_OIDC_TRUST_MFA n'est pas réglé : le code de l'application est alors demandé. « auth_time »
    (revendication facultative à ajouter dans l'inscription) doit dater de la tentative : c'est ce qui prouve que
    prompt=login a été suivi, Microsoft ne s'engageant pas sur max_age. Absent, ancien ou futur : code demandé.
    """
    if not _dispense_reglee():
        return False
    maintenant = time.time() if maintenant is None else maintenant
    auth_time, debut = charge.get("auth_time"), tentative.get("debut")
    if not _est_nombre(auth_time) or not _est_nombre(debut):
        return False
    if auth_time < debut - DECALAGE_HORLOGE or auth_time > maintenant + DECALAGE_HORLOGE:
        return False
    if auth_time + AGE_MAX_JETON < maintenant:
        return False
    amr = charge.get("amr")
    return isinstance(amr, list) and "mfa" in [m for m in amr if isinstance(m, str)]


@sensitive_variables("secrets")
def _panne(operation, erreur, *secrets):
    """Cause d'un passage en « indisponible » (ou « mal configuré » : fournisseur incohérent avec les réglages) dans le
    journal du serveur, secret client et code masqués."""
    etat = "mal configuré" if isinstance(erreur, FournisseurIncoherent) else "indisponible"
    noter_panne("microsoft", operation, erreur, secrets=(_texte("SENIORS_OIDC_CLIENT_SECRET"), *secrets), etat=etat)


@sensitive_variables("code", "reponse", "tentative")
def echanger(code, state, tentative):
    """Retour du fournisseur : renvoie un Resultat (jamais d'exception)."""
    if not est_active():
        return Resultat(MAL_CONFIGURE, detail="config")
    if (
        not isinstance(tentative, dict)
        or not isinstance(state, str)
        or not state
        or not hmac.compare_digest(str(tentative.get("state", "")).encode(), state.encode())
    ):
        return Resultat(JETON_INVALIDE, detail="state")
    debut = tentative.get("debut")
    if not _est_nombre(debut) or not 0 <= time.time() - debut <= DUREE_TENTATIVE:
        return Resultat(REFUSE, detail="expiree")
    if not isinstance(code, str) or not 0 < len(code) <= TAILLE_MAX_CODE or _caracteres_de_controle(code):
        return Resultat(REFUSE, detail="code")
    try:
        config = _config_utilisable()
        doc = _decouverte(config)
    except FournisseurIncoherent as erreur:
        _panne("découverte", erreur)
        return Resultat(MAL_CONFIGURE, detail=str(erreur)[:20])
    except Exception as erreur:  # noqa: BLE001
        _panne("découverte", erreur)
        return Resultat(INDISPONIBLE, detail="reseau")
    try:
        reponse = http_post_form(
            doc["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(),
                "client_id": config.client_id,
                "client_secret": _texte("SENIORS_OIDC_CLIENT_SECRET"),
                "code_verifier": tentative["verifieur"],
            },
        )
    except Exception as erreur:  # noqa: BLE001
        _panne("échange du code", erreur, code, tentative.get("verifieur"))
        return Resultat(INDISPONIBLE, detail="reseau")
    if not isinstance(reponse, dict):
        noter_panne("microsoft", "échange du code", detail=f"réponse inattendue ({type(reponse).__name__})")
        return Resultat(INDISPONIBLE, detail="reponse")
    if "error" in reponse:
        if reponse["error"] in ("invalid_client", "unauthorized_client"):
            return Resultat(MAL_CONFIGURE, detail=reponse["error"])
        return Resultat(REFUSE, detail="fournisseur")
    try:
        charge = verifier_jeton(reponse.get("id_token"), tentative.get("nonce"))
    except JetonInvalide as erreur:
        return Resultat(JETON_INVALIDE, detail=str(erreur)[:20])
    except FournisseurIncoherent as erreur:
        _panne("clés de signature", erreur)
        return Resultat(MAL_CONFIGURE, detail=str(erreur)[:20])
    except Exception as erreur:  # noqa: BLE001
        _panne("clés de signature", erreur)
        return Resultat(INDISPONIBLE, detail="cles")
    return Resultat(
        OK,
        identifiant=charge["oid"].lower(),
        nom=str(charge.get("name", ""))[:150],
        email=str(charge.get("preferred_username", ""))[:200],
        mfa=_preuve_mfa(charge, tentative),
    )


# Erreurs normalisées renvoyées dans l'adresse de retour (RFC 6749 4.1.2.1, OpenID Connect Core 3.1.2.6) : seules
# ces valeurs sont journalisées, toute autre devient « autre ».
ERREURS_FOURNISSEUR = (
    "access_denied", "invalid_request", "unauthorized_client", "unsupported_response_type", "invalid_scope",
    "server_error", "temporarily_unavailable", "interaction_required", "login_required",
    "account_selection_required", "consent_required",
)


def erreur_fournisseur(valeur):
    return valeur if valeur in ERREURS_FOURNISSEUR else "autre"


def identifiant_depuis_saisie(texte):
    """« ID d'objet » saisi par l'administrateur (GUID) → identifiant normalisé, ou ''."""
    propre = (texte or "").strip().strip("{}").lower()
    return propre if _GUID.fullmatch(propre) else ""
