"""Jours fériés en France métropolitaine (calcul, sans service extérieur)."""

import datetime as dt
import functools


def paques(annee):
    """Dimanche de Pâques (algorithme de Meeus / Jones / Butcher, calendrier grégorien)."""
    a = annee % 19
    b, c = divmod(annee, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    mois, jour = divmod(h + ell - 7 * m + 114, 31)
    return dt.date(annee, mois, jour + 1)


@functools.lru_cache(maxsize=32)
def feries(annee):
    p = paques(annee)
    return {
        dt.date(annee, 1, 1): "Jour de l'An",
        p + dt.timedelta(days=1): "Lundi de Pâques",
        dt.date(annee, 5, 1): "Fête du Travail",
        dt.date(annee, 5, 8): "Victoire 1945",
        p + dt.timedelta(days=39): "Ascension",
        p + dt.timedelta(days=50): "Lundi de Pentecôte",
        dt.date(annee, 7, 14): "Fête nationale",
        dt.date(annee, 8, 15): "Assomption",
        dt.date(annee, 11, 1): "Toussaint",
        dt.date(annee, 11, 11): "Armistice 1918",
        dt.date(annee, 12, 25): "Noël",
    }


def ferie(jour):
    """Nom du jour férié, ou None."""
    return feries(jour.year).get(jour)
