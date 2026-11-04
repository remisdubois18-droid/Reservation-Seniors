"""Chiffrement du secret de double authentification (TOTP) avec une clé hors de la base.

Même principe que Rendevo : stocké en clair, le secret TOTP permettrait à quiconque lit une copie de la base de
fabriquer les codes des agents. Il est donc chiffré avec SENIORS_TOTP_KEY (fichier /etc/seniors/seniors.env).

Construction (bibliothèque standard seulement, HMAC-SHA256 partout) : « chiffrer puis authentifier ».
- Sous-clés dérivées de la clé du serveur par HMAC avec des étiquettes distinctes (chiffrement, intégrité).
- Nonce aléatoire de 16 octets ; flux = HMAC(Kc, nonce ‖ compteur) ; chiffré = texte ⊕ flux.
- Étiquette = HMAC(Km, contexte ‖ nonce ‖ chiffré), vérifiée à temps constant AVANT de déchiffrer.
- Format stocké : « t1:<base64url(nonce ‖ chiffré ‖ étiquette)> ».

Ne protège pas contre quelqu'un qui lit à la fois la base ET le fichier de configuration du serveur.
"""

import base64
import binascii
import hashlib
import hmac
import secrets

from django.conf import settings
from django.db import models

VERSION = "t1"
NONCE_BYTES = 16
TAG_BYTES = 32
CONTEXTE_TOTP = b"core.Agent.totp_secret"


class SecretIllisible(ValueError):
    """Valeur chiffrée altérée, ou clé du serveur changée."""


def cle_serveur():
    key = settings.SENIORS_TOTP_KEY or ("derivee:" + settings.SECRET_KEY)
    return key.encode("utf-8")


def sous_cle(etiquette):
    return hmac.new(cle_serveur(), etiquette.encode("ascii"), hashlib.sha256).digest()


def _flux(cle, nonce, longueur):
    blocs = []
    compteur = 0
    while sum(len(b) for b in blocs) < longueur:
        blocs.append(hmac.new(cle, nonce + compteur.to_bytes(4, "big"), hashlib.sha256).digest())
        compteur += 1
    return b"".join(blocs)[:longueur]


def chiffrer(texte, contexte=CONTEXTE_TOTP):
    donnees = texte.encode("utf-8")
    nonce = secrets.token_bytes(NONCE_BYTES)
    flux = _flux(sous_cle("chiffrement"), nonce, len(donnees))
    chiffre = bytes(a ^ b for a, b in zip(donnees, flux))
    etiquette = hmac.new(sous_cle("integrite"), contexte + nonce + chiffre, hashlib.sha256).digest()
    return f"{VERSION}:" + base64.urlsafe_b64encode(nonce + chiffre + etiquette).decode("ascii")


def dechiffrer(valeur, contexte=CONTEXTE_TOTP):
    if not valeur.startswith(VERSION + ":"):
        raise SecretIllisible("format inconnu")
    try:
        brut = base64.urlsafe_b64decode(valeur[len(VERSION) + 1 :].encode("ascii"))
    except (binascii.Error, ValueError) as erreur:
        raise SecretIllisible("base64") from erreur
    if len(brut) < NONCE_BYTES + TAG_BYTES:
        raise SecretIllisible("trop court")
    nonce, chiffre, etiquette = brut[:NONCE_BYTES], brut[NONCE_BYTES:-TAG_BYTES], brut[-TAG_BYTES:]
    attendu = hmac.new(sous_cle("integrite"), contexte + nonce + chiffre, hashlib.sha256).digest()
    if not hmac.compare_digest(attendu, etiquette):
        raise SecretIllisible("étiquette")
    flux = _flux(sous_cle("chiffrement"), nonce, len(chiffre))
    return bytes(a ^ b for a, b in zip(chiffre, flux)).decode("utf-8")


class Illisible(str):
    """Secret présent en base mais illisible (clé changée, valeur altérée).

    Son texte « !illisible » n'est pas du base 32 : aucun code n'est accepté (échec fermé). La valeur brute est
    réenregistrée telle quelle : remettre la bonne clé suffit à tout retrouver.
    """

    def __new__(cls, brut):
        obj = super().__new__(cls, "!illisible")
        obj.brut = brut
        return obj


class ChampSecretChiffre(models.CharField):
    """Champ texte chiffré en base, en clair en Python."""

    def from_db_value(self, value, expression, connection):
        if not value:
            return ""
        try:
            return dechiffrer(value)
        except SecretIllisible:
            return Illisible(value)

    def get_prep_value(self, value):
        if isinstance(value, Illisible):
            return value.brut
        value = super().get_prep_value(value)
        if not value:
            return ""
        return chiffrer(value)


def empreinte(texte, usage):
    """Empreinte HMAC (codes de secours, jetons) avec une sous-clé propre à l'usage."""
    return hmac.new(sous_cle("empreinte:" + usage), texte.encode("utf-8"), hashlib.sha256).hexdigest()
