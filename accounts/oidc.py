"""Compte Microsoft de la collectivité (OpenID Connect, Entra ID) : le SEUL fichier qui parle au fournisseur.

Conception reprise de Rendevo (accounts/oidc.py), en plus court :
- bibliothèque standard uniquement (aucune dépendance de plus) ;
- aucune lecture ni écriture en base, aucun journal : on renvoie un `Resultat`. Retrouver le compte, journaliser
  et connecter est le travail de accounts/views.py ;
- `redeem` ne lève jamais d'exception ; tout ce qui n'est pas prévu est un refus ;
- flux « code d'autorisation » avec PKCE (S256), `state` et `nonce` à usage unique gardés en session ;
- jeton d'identité vérifié entièrement : signature RS256 avec une clé publiée par le fournisseur, émetteur,
  audience, dates, nonce et locataire. L'identifiant retenu est « oid » (immuable), jamais l'adresse e-mail ;
- HTTPS seulement, certificat vérifié, aucune redirection suivie, délais et tailles bornés.
"""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from django.conf import settings
from django.urls import reverse
from django.views.decorators.debug import sensitive_variables

DELAI = 5
TAILLE_MAX = 1_000_000
DECALAGE_HORLOGE = 120
AGE_MAX_JETON = 600
DUREE_TENTATIVE = 600
CACHE_SECONDES = 3600
SCOPES = "openid profile email"
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")

OK = "ok"
INDISPONIBLE = "indisponible"
MAL_CONFIGURE = "mal_configure"
REFUSE = "refuse"
JETON_INVALIDE = "jeton_invalide"


@dataclass(frozen=True)
class Resultat:
    statut: str
    identifiant: str = ""
    nom: str = ""
    email: str = ""
    mfa: bool = False
    detail: str = ""


def problemes_config():
    problemes = []
    issuer = settings.SENIORS_OIDC_ISSUER
    if not issuer:
        return ["SENIORS_OIDC_ISSUER vide"]
    if not issuer.startswith("https://"):
        problemes.append("SENIORS_OIDC_ISSUER doit commencer par https://")
    if not settings.SENIORS_OIDC_CLIENT_ID or not settings.SENIORS_OIDC_CLIENT_SECRET:
        problemes.append("SENIORS_OIDC_CLIENT_ID et SENIORS_OIDC_CLIENT_SECRET sont obligatoires")
    if not settings.SENIORS_OIDC_TENANT_ID:
        problemes.append("SENIORS_OIDC_TENANT_ID est obligatoire (seul le locataire de la collectivité est accepté)")
    return problemes


def est_active():
    return bool(settings.SENIORS_OIDC_ISSUER) and not problemes_config()


# --- Échanges HTTP (remplacés dans les tests) ---------------------------------------------------


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _ouvreur():
    contexte = ssl.create_default_context(cafile=settings.SENIORS_OIDC_CA_FILE or None)
    return urllib.request.build_opener(_SansRedirection(), urllib.request.HTTPSHandler(context=contexte))


def _lire(requete):
    if not requete.full_url.startswith("https://"):
        raise ValueError("HTTPS obligatoire")
    with _ouvreur().open(requete, timeout=DELAI) as reponse:  # noqa: S310 — https vérifié ci-dessus
        corps = reponse.read(TAILLE_MAX + 1)
    if len(corps) > TAILLE_MAX:
        raise ValueError("réponse trop grande")
    return json.loads(corps)


def http_get_json(url):
    return _lire(urllib.request.Request(url, headers={"Accept": "application/json"}))  # noqa: S310


@sensitive_variables("donnees")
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


def reset_state():
    with _verrou:
        _cache.clear()


def _decouverte():
    with _verrou:
        entree = _cache.get("decouverte")
        if entree and entree[0] > time.monotonic():
            return entree[1]
    issuer = settings.SENIORS_OIDC_ISSUER.rstrip("/")
    doc = http_get_json(issuer + "/.well-known/openid-configuration")
    if doc.get("issuer", "").rstrip("/") != issuer:
        raise ValueError("émetteur différent")
    for cle in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not str(doc.get(cle, "")).startswith("https://"):
            raise ValueError("point d'accès invalide")
    with _verrou:
        _cache["decouverte"] = (time.monotonic() + CACHE_SECONDES, doc)
    return doc


def _cles(jwks_uri, rafraichir=False):
    with _verrou:
        entree = _cache.get("cles")
        if entree and entree[0] > time.monotonic() and not rafraichir:
            return entree[1]
    doc = http_get_json(jwks_uri)
    cles = {}
    for cle in doc.get("keys", []):
        if cle.get("kty") == "RSA" and cle.get("kid") and cle.get("n") and cle.get("e"):
            n = int.from_bytes(_b64(cle["n"]), "big")
            e = int.from_bytes(_b64(cle["e"]), "big")
            if 2048 <= n.bit_length() <= 8192 and e == 65537:
                cles[cle["kid"]] = (n, e)
    with _verrou:
        _cache["cles"] = (time.monotonic() + CACHE_SECONDES, cles)
    return cles


# --- Départ vers le fournisseur ------------------------------------------------------------------


def redirect_uri():
    return settings.SENIORS_SITE_URL + reverse("accounts:oidc_retour")


def nouvelle_tentative():
    verifieur = secrets.token_urlsafe(48)
    return {
        "state": secrets.token_urlsafe(24),
        "nonce": secrets.token_urlsafe(24),
        "verifieur": verifieur,
        "debut": int(time.time()),
    }


def adresse_autorisation(tentative):
    """Adresse de la page de connexion Microsoft, ou None si le fournisseur est injoignable."""
    try:
        doc = _decouverte()
    except Exception:  # noqa: BLE001
        return None
    defi = base64.urlsafe_b64encode(hashlib.sha256(tentative["verifieur"].encode("ascii")).digest()).rstrip(b"=")
    parametres = {
        "client_id": settings.SENIORS_OIDC_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": redirect_uri(),
        "scope": SCOPES,
        "state": tentative["state"],
        "nonce": tentative["nonce"],
        "code_challenge": defi.decode("ascii"),
        "code_challenge_method": "S256",
        "response_mode": "query",
    }
    return doc["authorization_endpoint"] + "?" + urllib.parse.urlencode(parametres)


# --- Retour : échange du code et vérification du jeton ------------------------------------------


def _b64(texte):
    texte = texte + "=" * (-len(texte) % 4)
    return base64.urlsafe_b64decode(texte.encode("ascii"))


def verifier_signature_rs256(message, signature, n, e):
    """Vérification RSASSA-PKCS1-v1_5 avec SHA-256 (RFC 8017, section 8.2.2)."""
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    attendu = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, attendu)


def verifier_jeton(jeton, nonce, maintenant=None):
    """Claims du jeton d'identité si tout est valable, sinon ValueError (cause en message)."""
    maintenant = time.time() if maintenant is None else maintenant
    if not isinstance(jeton, str) or len(jeton) > 16000 or jeton.count(".") != 2:
        raise ValueError("format")
    entete_b64, charge_b64, signature_b64 = jeton.split(".")
    try:
        entete = json.loads(_b64(entete_b64))
        charge = json.loads(_b64(charge_b64))
        signature = _b64(signature_b64)
    except (ValueError, binascii.Error) as erreur:
        raise ValueError("format") from erreur
    if entete.get("alg") != "RS256":
        raise ValueError("alg")
    doc = _decouverte()
    cles = _cles(doc["jwks_uri"])
    kid = entete.get("kid")
    if kid not in cles:
        cles = _cles(doc["jwks_uri"], rafraichir=True)
    if kid not in cles:
        raise ValueError("kid")
    n, e = cles[kid]
    if not verifier_signature_rs256(f"{entete_b64}.{charge_b64}".encode("ascii"), signature, n, e):
        raise ValueError("signature")
    if charge.get("iss", "").rstrip("/") != settings.SENIORS_OIDC_ISSUER.rstrip("/"):
        raise ValueError("iss")
    aud = charge.get("aud")
    if aud != settings.SENIORS_OIDC_CLIENT_ID and not (
        isinstance(aud, list) and aud == [settings.SENIORS_OIDC_CLIENT_ID]
    ):
        raise ValueError("aud")
    for cle in ("exp", "iat"):
        if not isinstance(charge.get(cle), int | float):
            raise ValueError(cle)
    if charge["exp"] < maintenant - DECALAGE_HORLOGE:
        raise ValueError("exp")
    if charge.get("nbf") is not None and charge["nbf"] > maintenant + DECALAGE_HORLOGE:
        raise ValueError("nbf")
    if not (maintenant - AGE_MAX_JETON - DECALAGE_HORLOGE <= charge["iat"] <= maintenant + DECALAGE_HORLOGE):
        raise ValueError("iat")
    if not nonce or not hmac.compare_digest(str(charge.get("nonce", "")), nonce):
        raise ValueError("nonce")
    if str(charge.get("tid", "")).lower() != settings.SENIORS_OIDC_TENANT_ID.lower():
        raise ValueError("tid")
    if not charge.get("oid"):
        raise ValueError("oid")
    return charge


@sensitive_variables("code", "reponse", "tentative")
def echanger(code, state, tentative):
    """Retour du fournisseur : renvoie un Resultat (jamais d'exception)."""
    if not est_active():
        return Resultat(MAL_CONFIGURE, detail="config")
    if not tentative or not state or not hmac.compare_digest(str(tentative.get("state", "")), str(state)):
        return Resultat(JETON_INVALIDE, detail="state")
    if time.time() - tentative.get("debut", 0) > DUREE_TENTATIVE:
        return Resultat(REFUSE, detail="expiree")
    if not code or len(code) > 8000:
        return Resultat(REFUSE, detail="code")
    try:
        doc = _decouverte()
        reponse = http_post_form(
            doc["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(),
                "client_id": settings.SENIORS_OIDC_CLIENT_ID,
                "client_secret": settings.SENIORS_OIDC_CLIENT_SECRET,
                "code_verifier": tentative["verifieur"],
            },
        )
    except Exception:  # noqa: BLE001
        return Resultat(INDISPONIBLE, detail="reseau")
    if "error" in reponse:
        if reponse["error"] in ("invalid_client", "unauthorized_client"):
            return Resultat(MAL_CONFIGURE, detail=reponse["error"])
        return Resultat(REFUSE, detail="fournisseur")
    try:
        charge = verifier_jeton(reponse.get("id_token"), tentative["nonce"])
    except ValueError as erreur:
        return Resultat(JETON_INVALIDE, detail=str(erreur)[:20])
    except Exception:  # noqa: BLE001
        return Resultat(INDISPONIBLE, detail="cles")
    amr = charge.get("amr") or []
    return Resultat(
        OK,
        identifiant=str(charge["oid"]).lower(),
        nom=str(charge.get("name", ""))[:150],
        email=str(charge.get("preferred_username", ""))[:200],
        mfa=isinstance(amr, list) and "mfa" in amr,
    )


def identifiant_depuis_saisie(texte):
    """« ID d'objet » saisi par l'administrateur (GUID) → identifiant normalisé, ou ''."""
    propre = (texte or "").strip().strip("{}").lower()
    morceaux = propre.split("-")
    if [len(m) for m in morceaux] != [8, 4, 4, 4, 12] or any(c not in "0123456789abcdef-" for c in propre):
        return ""
    return propre
