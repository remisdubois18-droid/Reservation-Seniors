"""Administration des référentiels : activités, formules, sites et lieux, intervenants (7.7).

Un élément qui ne sert plus est désactivé (archivé) : les séances passées et les statistiques le gardent. Seule une
activité sans aucune inscription ni réglage de droits peut être supprimée pour de bon. Chaque création, modification ou
suppression est journalisée.
"""

import uuid as uuid_module
from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from administration.forms_referentiels import ActiviteForm, EnsembleForm, FormuleForm, LieuForm
from core import journal
from core.decorators import exige
from core.journal import C
from core.models import Activite, DroitSecteur, Ensemble, FeuillePointage, Formule, Inscription, Lieu
from core.services.seances import seances_a_venir

HORS_SECTEUR = "Vos droits sont limités à certains sites ou activités : vous ne pouvez pas modifier cet élément."


def _exiger(permis):
    if not permis:
        raise PermissionDenied(HORS_SECTEUR)


def _section(request):
    request.section = "administration"


def _changements(form):
    return {champ: str(form.cleaned_data.get(champ)) for champ in form.changed_data}


@exige(lambda d: d.peut_gerer_referentiels())
def activites(request):
    _section(request)
    toutes = Activite.objects.select_related("ensemble").prefetch_related("formules").order_by("-actif", "nom")
    return render(
        request,
        "administration/activites.html",
        {"activites": [a for a in toutes if request.droits.peut_regler_activite(a)], "retour": _retour(request, "")},
    )


def _retour(request, defaut):
    """Page d'où l'on vient (« ?retour=/activites/… », espace Activités), si c'est une adresse de l'application."""
    adresse = request.POST.get("retour") or request.GET.get("retour") or ""
    if adresse.startswith("/") and url_has_allowed_host_and_scheme(adresse, allowed_hosts={request.get_host()}):
        return adresse
    return defaut


def bilan_activite(activite):
    """Ce qui empêche de supprimer ou d'archiver une activité."""
    seances = activite.seances.all()
    inscriptions = Inscription.objects.filter(seance__activite=activite).count()
    pointages = FeuillePointage.objects.filter(seance__activite=activite).count()
    reglages = DroitSecteur.objects.filter(activite=activite).count()
    a_venir = seances_a_venir(activite)
    return {
        "nb_seances": seances.count(),
        "nb_inscriptions": inscriptions,
        "a_venir": a_venir,
        "nb_reglages": reglages,
        # Supprimable seulement sans aucune trace de participant (inscription ou pointage) : rien à perdre. Un
        # réglage de droits sur cette activité (DroitSecteur) est gardé avec elle.
        "supprimable": inscriptions == 0 and pointages == 0 and reglages == 0,
        "archivable": activite.actif and not a_venir,
    }


@exige(lambda d: d.peut_gerer_referentiels())
def activite(request, uuid=None):
    _section(request)
    instance = get_object_or_404(Activite, uuid=uuid) if uuid else None
    _exiger(instance is None or request.droits.peut_regler_activite(instance))
    retour = _retour(request, "")
    form = ActiviteForm(request.POST or None, instance=instance, acteur=request.user)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        action = "activite_modifiee" if instance else "activite_creee"
        journal.noter(request, C.PARAMETRES, action, f"Activité « {objet.nom} » {'modifiée' if instance else 'créée'}",
                      details=_changements(form))
        messages.success(request, "Activité enregistrée.")
        return redirect(retour or "administration:activites")
    return render(request, "administration/activite_form.html", {
        "form": form, "instance": instance, "retour": retour,
        "bilan": bilan_activite(instance) if instance else None,
    })


@require_POST
@exige(lambda d: d.peut_gerer_referentiels())
def activite_supprimer(request, uuid):
    """Supprime une activité sans aucune inscription ni pointage (avec ses séances vides), ou l'archive."""
    activite = get_object_or_404(Activite, uuid=uuid)
    _exiger(request.droits.peut_regler_activite(activite))
    with transaction.atomic():
        activite = Activite.objects.select_for_update().get(pk=activite.pk)
        bilan = bilan_activite(activite)
        if request.POST.get("action") == "supprimer":
            if not bilan["supprimable"]:
                raison = ("des collègues ont un réglage de droits sur elle" if bilan["nb_reglages"]
                          else "elle a des inscriptions")
                messages.error(request, f"Cette activité ne peut pas être supprimée : {raison}. Archivez-la.")
                return redirect("administration:activite", uuid=activite.uuid)
            nom = activite.nom
            activite.seances.all().delete()
            activite.delete()
            journal.noter(request, C.PARAMETRES, "activite_supprimee",
                          f"Activité « {nom} » supprimée ({bilan['nb_seances']} séance(s) sans inscription)")
            messages.success(request, f"L’activité « {nom} » est supprimée.")
            return redirect("administration:activites")
        if not bilan["archivable"]:
            messages.error(request, "Annulez d’abord les séances à venir de cette activité : les inscrits seront "
                                    "prévenus.")
            return redirect("administration:activite", uuid=activite.uuid)
        activite.actif = False
        activite.save(update_fields=["actif"])
        journal.noter(request, C.PARAMETRES, "activite_archivee", f"Activité « {activite.nom} » archivée")
    messages.success(request, f"L’activité « {activite.nom} » est archivée : elle n’est plus proposée pour de "
                              "nouvelles séances. Son historique et ses statistiques sont gardés.")
    return redirect("administration:activites")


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
                    "Endroit précis d’une séance (salle, parc, gymnase…), rattaché à un ou plusieurs sites. Le nom est "
                    "unique dans chaque site : deux sites peuvent avoir chacun un lieu du même nom.",
                    "administration:sites"),
        Referentiel("sites", "Sites", "site", Ensemble, EnsembleForm,
                    "Maison des Aînés, Université du Temps de Vivre ou site extérieur, avec son adresse. Chaque "
                    "activité appartient à un site ; les droits des collègues et les statistiques peuvent se régler "
                    "par site.",
                    "administration:sites"),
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
    _exiger(request.droits.peut_regler_listes())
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
    if code == "lieux":
        _exiger(instance is None or request.droits.peut_regler_lieu(instance))
    elif code == "sites" and instance is not None:
        _exiger(request.droits.peut_regler_site(instance))
    else:
        _exiger(request.droits.peut_regler_listes())
    initial = {}
    site = Ensemble.objects.filter(uuid=request.GET.get("site")).first() if _uuid(request.GET.get("site")) else None
    if code == "lieux" and instance is None and site is not None:
        initial["sites"] = [site]  # « Ajouter un lieu à ce site »
    options = {"droits": request.droits} if code == "lieux" else {}
    form = ref.formulaire(request.POST or None, instance=instance, initial=initial, **options)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        journal.noter(request, C.PARAMETRES, f"{ref.singulier}_{'modifie' if instance else 'cree'}",
                      f"{ref.singulier.capitalize()} « {objet} » {'modifié(e)' if instance else 'créé(e)'}",
                      details=_changements(form))
        messages.success(request, "Enregistré.")
        if code == "lieux" and (instance is None or {"nom", "sites"} & set(form.changed_data)):
            _signaler_homonymes(request, objet)
        return redirect(ref.retour, code=code) if ref.retour == "administration:referentiel" else redirect(ref.retour)
    return render(request, "administration/referentiel_form.html", {"ref": ref, "form": form, "instance": instance})


def _signaler_homonymes(request, lieu):
    """Même nom qu'un lieu d'un autre site : deux lieux distincts (une séance dans l'un n'occupe pas l'autre). On le
    dit, au cas où il s'agirait en fait de la même salle, à partager."""
    for autre in Lieu.objects.filter(nom__iexact=lieu.nom).exclude(pk=lieu.pk).prefetch_related("sites"):
        sites = [f"« {site.nom} »" for site in autre.sites.all()]
        ou = (f"pour le site {sites[0]}" if len(sites) == 1 else f"pour les sites {', '.join(sites)}" if sites
              else "sans site")
        messages.info(
            request,
            f"Un lieu « {autre.nom} » existe aussi {ou} : ce sont deux lieux distincts, une séance dans l’un "
            "n’occupe pas l’autre. S’il s’agit de la même salle, cochez tous ses sites sur un seul des deux lieux "
            "et désactivez l’autre.",
        )


def _uuid(valeur):
    try:
        return uuid_module.UUID(str(valeur))
    except ValueError:
        return None


@exige(lambda d: d.peut_gerer_referentiels())
def sites(request):
    """Sites (niveau 1, avec adresse) et leurs lieux (niveau 2, rattachés à un ou plusieurs sites)."""
    _section(request)
    d = request.droits
    tous = list(Ensemble.objects.prefetch_related("lieux__sites").order_by("-actif", "ordre", "nom"))
    for site in tous:
        site.reglable = d.peut_regler_site(site)
        site.lieux_affiches = [(lieu, d.peut_regler_lieu(lieu)) for lieu in site.lieux.all()]
    sans_site = Lieu.objects.filter(sites__isnull=True).order_by("nom")
    return render(request, "administration/sites.html", {
        "sites": tous, "sans_site": sans_site if d.peut_regler_listes() else [], "peut_ajouter": d.peut_regler_listes(),
    })
