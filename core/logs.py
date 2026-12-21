"""Journaux : le jeton d'un lien personnel n'est jamais écrit en clair ; cause des pannes de connexion.

Django écrit l'adresse des requêtes refusées ou en erreur (404, 429, 403 de la protection contre la falsification de
requête…) : pour /annuler/<jeton>/ et /pointage/<jeton>/, le jeton est remplacé par « [masqué] » ; pour le lien qui
fait choisir un mot de passe (/connexion/mot-de-passe/<compte>/<jeton>/), tout ce qui suit.
"""

import logging
import re

_JETON = re.compile(r"(/(?:annuler|pointage)/)[^/\s?\"']+")
_MOT_DE_PASSE = re.compile(r"(/connexion/mot-de-passe/)[^\s?\"']+")


def masquer(texte):
    return _MOT_DE_PASSE.sub(r"\1[masqué]", _JETON.sub(r"\1[masqué]", texte))


class MasquerJetons(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        if "/annuler/" in message or "/pointage/" in message or "/connexion/mot-de-passe/" in message:
            record.msg, record.args = masquer(message), ()
        return True


# --- Pannes de l'annuaire et du compte Microsoft (constat COD-07) -------------------------------------------------

journal_auth = logging.getLogger("seniors.auth")

# Ce qui ressemble à un jeton (trois parties base64 séparées par des points, comme un jeton d'identité), à un long
# secret (32 caractères base64 ou plus) ou à un paramètre sensible d'une adresse ou d'un formulaire.
_JETON_JWT = re.compile(r"[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*")
_LONG_SECRET = re.compile(r"[A-Za-z0-9_\-+/]{32,}={0,2}")
_PARAMETRE = re.compile(
    r"((?:code|state|nonce|id_token|access_token|client_secret|code_verifier|password|mot_de_passe)=)[^&\s'\"]+",
    re.IGNORECASE,
)
TAILLE_MAX_CAUSE = 300


def cause(erreur, secrets=()):
    """« module.Classe : message » d'une exception, sans secret ni jeton, sur une ligne, 300 caractères au plus.

    `secrets` : valeurs qui ne doivent jamais apparaître (secret client, mot de passe du compte de service, mot de
    passe saisi), remplacées avant tout le reste."""
    classe = type(erreur)
    nom = classe.__qualname__ if classe.__module__ == "builtins" else f"{classe.__module__}.{classe.__qualname__}"
    message = str(erreur)
    for secret in secrets:
        if isinstance(secret, str) and secret:
            message = message.replace(secret, "[masqué]")
    message = _PARAMETRE.sub(r"\1[masqué]", message)
    message = _JETON_JWT.sub("[jeton masqué]", message)
    message = _LONG_SECRET.sub("[masqué]", message)
    message = " ".join("".join(c if c.isprintable() else " " for c in message).split())
    texte = f"{nom} : {message}" if message else nom
    return texte[:TAILLE_MAX_CAUSE]


def noter_panne(source, operation, erreur=None, detail="", secrets=()):
    """Une ligne « seniors.auth » (niveau WARNING) à chaque passage en « indisponible » : source (« annuaire »,
    « microsoft »), opération, puis la cause (classe et message de l'exception) ou un détail, jamais un secret."""
    texte = cause(erreur, secrets) if erreur is not None else (detail or "cause inconnue")
    journal_auth.warning("%s indisponible (%s) : %s", source, operation, texte)
