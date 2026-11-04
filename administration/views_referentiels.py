"""Administration des référentiels : activités, formules, lieux, ensembles, intervenants (7.7).

Rien ne se supprime : un élément qui ne sert plus est désactivé (les séances passées et les statistiques le
gardent). Chaque création ou modification est journalisée.
"""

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


REFERENTIELS = {
    r.code: r
    for r in (
        Referentiel("formules", "Formules", "formule", Formule, FormuleForm,
                    "Formules d’adhésion. Leur nombre et leurs noms se modifient ici ; chaque activité indique les "
                    "formules qui y donnent accès."),
        Referentiel("lieux", "Lieux", "lieu", Lieu, LieuForm, "Salles et lieux de rendez-vous des activités."),
        Referentiel("ensembles", "Ensembles", "ensemble", Ensemble, EnsembleForm,
                    "Grands ensembles d’activités (Maison des Aînés, Université du Temps de Vivre…). Ils servent aussi "
                    "de secteurs pour les droits et de filtre dans les statistiques."),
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
    form = ref.formulaire(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        journal.noter(request, C.PARAMETRES, f"{ref.singulier}_{'modifie' if instance else 'cree'}",
                      f"{ref.singulier.capitalize()} « {objet} » {'modifié(e)' if instance else 'créé(e)'}",
                      details=_changements(form))
        messages.success(request, "Enregistré.")
        return redirect("administration:referentiel", code=code)
    return render(request, "administration/referentiel_form.html", {"ref": ref, "form": form, "instance": instance})
