"""Administration des référentiels : activités, formules, sites et lieux, intervenants (7.7).

Rien ne se supprime : un élément qui ne sert plus est désactivé (les séances passées et les statistiques le
gardent). Chaque création ou modification est journalisée.
"""

import uuid as uuid_module
from dataclasses import dataclass

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from administration.forms_referentiels import ActiviteForm, EnsembleForm, FormuleForm, IntervenantForm, LieuForm
from core import journal
from core.decorators import exige
from core.journal import C
from core.models import Activite, Ensemble, Formule, Intervenant, Lieu


def _section(request):
    request.section = "administration"


def _changements(form):
    return {champ: str(form.cleaned_data.get(champ)) for champ in form.changed_data}


@exige(lambda d: d.peut_gerer_referentiels())
def activites(request):
    _section(request)
    return render(
        request,
        "administration/activites.html",
        {"activites": Activite.objects.select_related("ensemble").prefetch_related("formules").order_by(
            "-actif", "nom"
        )},
    )


@exige(lambda d: d.peut_gerer_referentiels())
def activite(request, uuid=None):
    _section(request)
    instance = get_object_or_404(Activite, uuid=uuid) if uuid else None
    form = ActiviteForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        action = "activite_modifiee" if instance else "activite_creee"
        journal.noter(request, C.PARAMETRES, action, f"Activité « {objet.nom} » {'modifiée' if instance else 'créée'}",
                      details=_changements(form))
        messages.success(request, "Activité enregistrée.")
        return redirect("administration:activites")
    return render(request, "administration/activite_form.html", {"form": form, "instance": instance})


@dataclass(frozen=True)
class Referentiel:
    code: str
    titre: str
    singulier: str
    modele: type
    formulaire: type
    aide: str
    retour: str = "administration:referentiel"  # écran où l'on revient après l'enregistrement


REFERENTIELS = {
    r.code: r
    for r in (
        Referentiel("formules", "Formules", "formule", Formule, FormuleForm,
                    "Formules d’adhésion. Leur nombre et leurs noms se modifient ici ; chaque activité indique les "
                    "formules qui y donnent accès."),
        Referentiel("lieux", "Lieux", "lieu", Lieu, LieuForm,
                    "Endroit précis d’une séance (salle, parc, gymnase…), rattaché à un ou plusieurs sites.",
                    "administration:sites"),
        Referentiel("sites", "Sites", "site", Ensemble, EnsembleForm,
                    "Maison des Aînés, Université du Temps de Vivre ou site extérieur, avec son adresse. Chaque "
                    "activité appartient à un site ; les droits des collègues et les statistiques peuvent se régler "
                    "par site.",
                    "administration:sites"),
        Referentiel("intervenants", "Intervenants", "intervenant", Intervenant, IntervenantForm,
                    "Personnes qui animent les séances. Un intervenant peut être relié à un compte « pointage seul »."),
    )
}


def _referentiel(code):
    if code not in REFERENTIELS:
        raise Http404
    return REFERENTIELS[code]


@exige(lambda d: d.peut_gerer_referentiels())
def referentiel_liste(request, code):
    _section(request)
    ref = _referentiel(code)
    if ref.retour != "administration:referentiel":
        return redirect(ref.retour)
    return render(
        request,
        "administration/referentiel_liste.html",
        {"ref": ref, "objets": ref.modele.objects.order_by("-actif", *ref.modele._meta.ordering)},
    )


@exige(lambda d: d.peut_gerer_referentiels())
def referentiel_objet(request, code, uuid=None):
    _section(request)
    ref = _referentiel(code)
    instance = get_object_or_404(ref.modele, uuid=uuid) if uuid else None
    initial = {}
    site = Ensemble.objects.filter(uuid=request.GET.get("site")).first() if _uuid(request.GET.get("site")) else None
    if code == "lieux" and instance is None and site is not None:
        initial["sites"] = [site]  # « Ajouter un lieu à ce site »
    form = ref.formulaire(request.POST or None, instance=instance, initial=initial)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        journal.noter(request, C.PARAMETRES, f"{ref.singulier}_{'modifie' if instance else 'cree'}",
                      f"{ref.singulier.capitalize()} « {objet} » {'modifié(e)' if instance else 'créé(e)'}",
                      details=_changements(form))
        messages.success(request, "Enregistré.")
        return redirect(ref.retour, code=code) if ref.retour == "administration:referentiel" else redirect(ref.retour)
    return render(request, "administration/referentiel_form.html", {"ref": ref, "form": form, "instance": instance})


def _uuid(valeur):
    try:
        return uuid_module.UUID(str(valeur))
    except ValueError:
        return None


@exige(lambda d: d.peut_gerer_referentiels())
def sites(request):
    """Sites (niveau 1, avec adresse) et leurs lieux (niveau 2, rattachés à un ou plusieurs sites)."""
    _section(request)
    tous = list(Ensemble.objects.prefetch_related("lieux").order_by("-actif", "ordre", "nom"))
    sans_site = Lieu.objects.filter(sites__isnull=True).order_by("nom")
    return render(request, "administration/sites.html", {"sites": tous, "sans_site": sans_site})
