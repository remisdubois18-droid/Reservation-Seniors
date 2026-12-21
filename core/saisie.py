"""Lecture prudente des valeurs reçues dans l'adresse d'une page ou un envoi (identifiants, dates, textes).

Une valeur mal formée, même envoyée exprès, doit donner un refus propre ou la valeur par défaut de l'écran, jamais une
erreur du serveur : identifiant qui n'en est pas un, date hors de toute plage utile, octet nul refusé par PostgreSQL.
"""

import datetime as dt
import re
import uuid

# Plage des dates acceptées dans l'adresse d'une page : bien au-delà de tout usage, assez loin des limites de Python
# (an 1, an 9999) pour que « semaine suivante » ou « fin du mois » ne débordent jamais.
DATE_MIN = dt.date(2000, 1, 1)
DATE_MAX = dt.date(2100, 12, 31)

_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")


def identifiant(valeur):
    """L'identifiant (UUID) contenu dans valeur, ou None s'il n'est pas valable."""
    if valeur is None or isinstance(valeur, uuid.UUID):
        return valeur
    try:
        return uuid.UUID(str(valeur))
    except ValueError:
        return None


def date(valeur):
    """La date (AAAA-MM-JJ) contenue dans valeur, ou None si elle est mal formée ou hors de la plage utile."""
    try:
        jour = dt.date.fromisoformat(str(valeur or ""))
    except ValueError:
        return None
    return jour if DATE_MIN <= jour <= DATE_MAX else None


def date_heure_valable(moment):
    """Vrai si la date d'un instant reçu reste dans la plage utile."""
    return DATE_MIN <= moment.date() <= DATE_MAX


def texte(valeur, longueur):
    """Texte de recherche sur une ligne : sans caractère de contrôle (l'octet nul est refusé par PostgreSQL)."""
    return _CONTROLE.sub(" ", str(valeur or "")).strip()[:longueur]


def code(valeur, longueur):
    """Code cherché tel quel (profil préréglé…) : vide s'il contient un caractère de contrôle, qui ne peut être que
    fabriqué (et l'octet nul est refusé par PostgreSQL)."""
    valeur = str(valeur or "")
    return "" if a_des_controles(valeur) else valeur[:longueur]


def a_des_controles(valeur):
    """Vrai si le texte contient un retour à la ligne, une tabulation ou un autre caractère de contrôle."""
    return bool(_CONTROLE.search(valeur or ""))
