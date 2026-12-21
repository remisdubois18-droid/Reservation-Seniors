"""Filtre des journaux : le jeton d'un lien personnel n'est jamais écrit en clair.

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
