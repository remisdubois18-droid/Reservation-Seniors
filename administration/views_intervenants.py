"""Intervenants (personnes qui animent les séances) et lien de pointage des intervenants extérieurs.

Le nom et le statut se gèrent avec le droit « activités et listes » ; le lien de pointage (e-mail, activités, date
de fin, envoi, révocation) avec le droit « comptes et droits », car il donne accès aux noms des inscrits.

Cloisonnement par site (audit du 21 décembre 2026, DRO-01) : le lien ne s'ouvre que sur des activités que la personne
connectée peut modifier, et le lien d'un intervenant qui pointe une activité qu'elle ne peut pas modifier (adresse,
activités, date, envoi) ne se règle pas : elle pourrait sinon s'envoyer le lien et pointer un autre site. Le rendre
inutilisable reste possible : cela ne donne aucun accès.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from administration.forms_referentiels import IntervenantForm
from core import journal, timeutils
from core.decorators import exige
from core.journal import C
from core.models import Intervenant, Parametres
from core.services import lien_pointage


def _section(request):
    request.section = "administration"


def _peut(d):
    return d.peut_gerer_referentiels() or d.peut_gerer_comptes()


def lien_reglable(d, intervenant):
    """Le lien de pointage de cet intervenant peut être réglé (adresse, activités, date) et envoyé par cette personne :
    droit « comptes », et toutes les activités qu'il pointe déjà sont modifiables par elle."""
    if not d.peut_gerer_comptes():
        return False
    if intervenant is None:
        return True
    return set(intervenant.activites_pointees.values_list("pk", flat=True)) <= d.activites_modifiables


@exige(_peut)
def liste(request):
    _section(request)
    intervenants = list(Intervenant.objects.prefetch_related("activites_pointees").order_by("-actif", "nom"))
    parametres = Parametres.charger()
    for i in intervenants:
        i.lien_ok = lien_pointage.lien_utilisable(i, parametres)
        i.lien_jusquau = lien_pointage.valable_jusquau(i, parametres)
    return render(request, "administration/intervenants.html", {
        "intervenants": intervenants,
        "peut_base": request.droits.peut_gerer_referentiels(),
        "peut_lien": request.droits.peut_gerer_comptes(),
    })


@exige(_peut)
def intervenant(request, uuid=None):
    _section(request)
    instance = get_object_or_404(Intervenant, uuid=uuid) if uuid else None
    d = request.droits
    peut_base = d.peut_regler_intervenant(instance) if instance else d.peut_gerer_referentiels()
    peut_lien = d.peut_gerer_comptes()
    reglable = lien_reglable(d, instance)
    if not peut_base and (instance is None or not peut_lien):
        raise PermissionDenied
    action = request.POST.get("action") if request.method == "POST" else None
    if action in ("envoyer_lien", "rendre_inutilisable"):
        if instance is None or not peut_lien or (action == "envoyer_lien" and not reglable):
            raise PermissionDenied
        if action == "envoyer_lien":
            try:
                lien_pointage.envoyer(request, instance)
            except lien_pointage.LienImpossible as erreur:
                messages.error(request, erreur.message)
            else:
                messages.success(request, f"Lien de pointage envoyé à {instance.email}.")
        else:
            lien_pointage.rendre_inutilisable(request, instance)
            messages.success(request, "Le lien ne fonctionne plus. Pour en donner un nouveau : « Envoyer le lien ».")
        return redirect("administration:intervenant", uuid=instance.uuid)

    avant_email = instance.email if instance else ""
    avant_actif = instance.actif if instance else True
    form = IntervenantForm(request.POST or None, instance=instance, base=peut_base, lien=reglable,
                           modifiables=d.activites_modifiables)
    if request.method == "POST" and form.is_valid():
        objet = form.save(commit=False)
        if objet.actif != avant_actif:
            # Point de départ de la durée de conservation des intervenants désactivés (core/services/conservation.py).
            objet.desactive_le = None if objet.actif else timeutils.now()
        objet.save()
        form.save_m2m()
        # Ni nom ni adresse dans le texte ni dans les détails du journal : l'identifiant suffit (nom affiché à la
        # lecture tant que l'intervenant existe).
        journal.noter(request, C.PARAMETRES, "intervenant_modifie" if instance else "intervenant_cree",
                      f"Intervenant {'modifié' if instance else 'créé'}",
                      details={"intervenant": str(objet.uuid),
                               **{champ: str(form.cleaned_data.get(champ)) for champ in form.changed_data
                                  if champ not in ("email", "nom")}})
        if instance and objet.email != avant_email:
            # Adresse changée : le lien envoyé à l'ancienne adresse ne fonctionne plus.
            lien_pointage.rendre_inutilisable(request, objet, raison="adresse e-mail changée")
        if not objet.exterieur or not objet.actif:
            lien_pointage.rendre_inutilisable(request, objet, raison="intervenant désactivé ou non extérieur")
        messages.success(request, "Enregistré.")
        return redirect("administration:intervenant", uuid=objet.uuid)
    return render(request, "administration/intervenant_form.html", {
        "form": form, "instance": instance, "peut_lien": peut_lien, "lien_reglable": reglable,
        "lien_ok": bool(instance) and lien_pointage.lien_utilisable(instance),
        "lien_jusquau": lien_pointage.valable_jusquau(instance) if instance else None,
    })
