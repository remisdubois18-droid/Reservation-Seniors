"""Filtre des journaux : le jeton du lien personnel d'annulation n'est jamais écrit en clair.

Django écrit l'adresse des requêtes refusées ou en erreur (404, 429, 403 de la protection contre la falsification de
requête…) : pour /annuler/<jeton>/ et /pointage/<jeton>/, le jeton est remplacé par « [masqué] ».
"""

import logging
import re

_JETON = re.compile(r"(/(?:annuler|pointage)/)[^/\s?\"']+")


def masquer(texte):
    return _JETON.sub(r"\1[masqué]", texte)


class MasquerJetons(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        if "/annuler/" in message or "/pointage/" in message:
            record.msg, record.args = masquer(message), ()
        return True
