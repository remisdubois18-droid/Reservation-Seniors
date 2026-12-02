"""Dates et heures : tout est calculé en heure de Paris (fuseau Europe/Paris).

Règle du projet : jamais de datetime.now() ni de date.today() ailleurs qu'ici (ruff, règle DTZ). Les tests
figent l'heure en remplaçant `now` (unittest.mock.patch("core.timeutils.now")).
"""

import datetime as dt
from zoneinfo import ZoneInfo

from django.utils import timezone

PARIS = ZoneInfo("Europe/Paris")

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]  # fmt: skip


def now():
    return timezone.now()


def local_now():
    return now().astimezone(PARIS)


def today():
    return local_now().date()


def aware(naive):
    """Date et heure « murale » de Paris → instant avec fuseau (gère les changements d'heure)."""
    return naive.replace(tzinfo=PARIS)


def lundi_de(jour):
    return jour - dt.timedelta(days=jour.weekday())


def date_longue(jour, annee=False):
    """« mardi 10 novembre » (et l'année si demandée)."""
    texte = f"{JOURS[jour.weekday()]} {jour.day}{'er' if jour.day == 1 else ''} {MOIS[jour.month - 1]}"
    return f"{texte} {jour.year}" if annee else texte


def heure_courte(heure):
    """9:30 → « 9h30 », 14:00 → « 14h00 »."""
    return f"{heure.hour}h{heure.minute:02d}"


def date_heure(valeur):
    """Instant → « 10/11/2026 à 9h40 » (heure de Paris)."""
    if not valeur:
        return ""
    local = valeur.astimezone(PARIS)
    return f"{local:%d/%m/%Y} à {heure_courte(local.time())}"


def debut_annee(annee):
    return dt.date(annee, 1, 1)


def fin_annee(annee):
    return dt.date(annee, 12, 31)
