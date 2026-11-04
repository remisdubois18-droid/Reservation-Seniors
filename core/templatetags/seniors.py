"""Balises de gabarit : pictogrammes SVG, dates en français, pluriels simples."""

import datetime as dt

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core import timeutils
from core.charte import ICONES

register = template.Library()


@register.simple_tag
def ic(nom, classe=""):
    """Pictogramme SVG (décoratif : aria-hidden)."""
    trace = ICONES.get(nom, ICONES["info"])
    return mark_safe(  # noqa: S308 — tracés constants de core/charte.py, classe échappée
        f'<svg class="ic {format_html("{}", classe)}" viewBox="0 0 24 24" aria-hidden="true">{trace}</svg>'
    )


@register.inclusion_tag("core/_aico.html")
def aico(activite, taille=""):
    """Pictogramme d'une activité dans sa pastille de couleur."""
    return {"activite": activite, "taille": taille}


@register.filter
def date_longue(valeur, annee=False):
    if isinstance(valeur, dt.datetime):
        valeur = valeur.astimezone(timeutils.PARIS).date()
    if not valeur:
        return ""
    texte = timeutils.date_longue(valeur, bool(annee))
    return texte[:1].upper() + texte[1:]


@register.filter
def date_texte(valeur, annee=False):
    """Date longue en minuscules, pour le milieu d'une phrase : « mardi 10 novembre »."""
    if isinstance(valeur, dt.datetime):
        valeur = valeur.astimezone(timeutils.PARIS).date()
    return timeutils.date_longue(valeur, bool(annee)) if valeur else ""


@register.filter
def date_relative(valeur):
    """« Aujourd'hui », « Demain », « Hier » ou la date longue."""
    aujourd_hui = timeutils.today()
    ecart = (valeur - aujourd_hui).days
    return {0: "Aujourd’hui", 1: "Demain", -1: "Hier"}.get(ecart) or date_longue(valeur)


@register.filter
def heure(valeur):
    if isinstance(valeur, dt.datetime):
        valeur = valeur.astimezone(timeutils.PARIS).time()
    return timeutils.heure_courte(valeur) if valeur else ""


@register.filter
def date_heure(valeur):
    """Instant → « 10/11/2026 à 9h40 » (heure de Paris)."""
    if not valeur:
        return ""
    local = valeur.astimezone(timeutils.PARIS)
    return f"{local:%d/%m/%Y} à {timeutils.heure_courte(local.time())}"


@register.filter
def jour_court(valeur):
    return timeutils.JOURS[valeur.weekday()].capitalize()


@register.filter
def mois(valeur):
    return timeutils.MOIS[valeur.month - 1]


MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


@register.filter
def mois_court(valeur):
    return MOIS_COURTS[valeur.month - 1]


@register.filter
def pluriel(nombre, formes):
    """{{ n|pluriel:"place,places" }}"""
    singulier, _, pluriel_ = formes.partition(",")
    try:
        n = int(nombre)
    except (TypeError, ValueError):
        n = 0
    return singulier if n <= 1 else (pluriel_ or singulier + "s")


@register.filter
def pourcent(valeur):
    if valeur is None:
        return "—"
    return f"{round(valeur)} %"


@register.filter
def lookup(dictionnaire, cle):
    return dictionnaire.get(cle) if dictionnaire else None
