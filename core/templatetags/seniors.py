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
def date_courte(valeur):
    """Date courte des listes, toujours de cette forme : « mar. 22 déc. »."""
    if isinstance(valeur, dt.datetime):
        valeur = valeur.astimezone(timeutils.PARIS).date()
    if not valeur:
        return ""
    return f"{timeutils.JOURS[valeur.weekday()][:3]}. {valeur.day} {MOIS_COURTS[valeur.month - 1]}"


@register.filter
def premier_mot(texte):
    """Premier mot d'un texte (le prénom d'un « Prénom Nom »)."""
    return (texte or "").split(" ", 1)[0]


@register.filter
def nom_liste(personne):
    """Listes triées par nom : « DUPONT Marie » (nom en capitales)."""
    return f"{(personne.nom or '').upper()} {personne.prenom or ''}".strip()


@register.filter
def nom_phrase(personne):
    """Dans une phrase : « Marie Dupont »."""
    return f"{personne.prenom or ''} {personne.nom or ''}".strip()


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
    return timeutils.date_heure(valeur)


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


# Ce que permet chaque droit, en langage courant (écran « Ajouter un collègue »).
DROITS_EN_CLAIR = {
    "seances": "gérer les séances et les inscriptions",
    "pointage": "faire le pointage",
    "ajout_sur_place": "ajouter quelqu’un au pointage",
    "confirmer": "valider les inscriptions en attente de confirmation",
    "participants": "voir et modifier les fiches des participants",
    "coordonnees": "voir leur téléphone et leur e-mail",
    "a_contacter": "voir les personnes à appeler",
    "renouvellement": "préparer le renouvellement de fin d’année",
    "absences": "voir les absences répétées",
    "statistiques": "voir les statistiques",
    "referentiels": "créer les activités, sites, lieux et intervenants",
    "parametres": "régler les paramètres et les e-mails",
    "journal": "consulter le journal",
    "comptes": "ajouter des collègues et régler leurs droits",
    "donnees_personnelles": "répondre aux demandes sur les données personnelles",
}
DROITS_PARTIELS = {"seances": "voir les séances et les inscrits", "participants": "voir les fiches des participants"}


@register.filter
def droits_du_role(modele):
    """Ce que permet un profil préréglé, en deux listes en langage courant (calculées par le module des droits) :
    {"tout": bool, "peut": [...], "ne_peut_pas": [...]}."""
    from core.permissions import NON, PARTIEL, resume_reglages

    peut, ne_peut_pas = [], []
    for ligne in resume_reglages(modele):
        texte = DROITS_EN_CLAIR.get(ligne["cle"], ligne["court"].lower())
        if ligne["etat"] == NON:
            ne_peut_pas.append(texte)
        elif ligne["etat"] == PARTIEL:
            peut.append(DROITS_PARTIELS.get(ligne["cle"], f"{texte} ({ligne['reponse'].lower()})"))
        else:
            peut.append(texte)
    return {"tout": not ne_peut_pas, "peut": peut, "ne_peut_pas": ne_peut_pas}


@register.filter
def erreurs_du_formulaire(form):
    """Erreurs d'un formulaire, pour le résumé placé en haut (core/_erreurs_form.html) : liste de
    {"cible": id du champ ou "", "libelle": nom du champ ou "", "message": texte}. Les erreurs générales viennent
    d'abord ; pour un groupe de boutons, la cible est la première case du groupe."""
    if not form or not getattr(form, "errors", None):
        return []
    lignes = [{"cible": "", "libelle": "", "message": e} for e in form.non_field_errors()]
    for champ in form:
        if not champ.errors:
            continue
        cible = ""
        if not champ.is_hidden:
            if champ.use_fieldset:
                sous = champ.subwidgets
                cible = sous[0].id_for_label if sous else ""
            else:
                cible = champ.id_for_label
        for e in champ.errors:
            lignes.append({"cible": cible, "libelle": "" if champ.is_hidden else champ.label, "message": e})
    return lignes
