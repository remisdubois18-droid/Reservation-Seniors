"""« Sécurité des connexions » : réglages de l'administrateur seul (adresse des alertes d'essais en série, plages
d'adresses du réseau de la collectivité), et état du frein global aux échecs de connexion (core/security.py)."""

from django.contrib import messages
from django.shortcuts import redirect, render

from accounts import directory
from accounts.services import politique_annuaire
from administration.forms import SecuriteConnexionsForm
from core import journal
from core.decorators import exige
from core.journal import C
from core.models import Parametres
from core.permissions import est_administrateur
from core.security import destinataires_alerte, echecs_recents, intervalle_frein, plages_collectivite


@exige(lambda d: d.actif and est_administrateur(d.user))
def securite(request):
    request.section = "administration"
    instance = Parametres.charger()
    annuaire = bool(directory.adresses())
    form = SecuriteConnexionsForm(request.POST or None, instance=instance, annuaire=annuaire)
    if request.method == "POST" and form.is_valid():
        changes = {champ: str(form.cleaned_data[champ]) for champ in form.changed_data}
        form.save(commit=False)
        instance.save(update_fields=[*form.fields, "modifie_le"])
        if changes:
            journal.noter(request, C.PARAMETRES, "securite_connexions_modifiee", "Sécurité des connexions modifiée",
                          details=changes)
        messages.success(request, "Réglages enregistrés.")
        return redirect("administration:securite")
    echecs = echecs_recents()
    essais_annuaire, minutes_annuaire = politique_annuaire()
    _, administrateurs = destinataires_alerte()
    return render(request, "administration/securite.html", {
        "form": form, "echecs": echecs, "intervalle": intervalle_frein(echecs),
        "plages": plages_collectivite(), "administrateurs": administrateurs, "mon_adresse": request.client_ip,
        "annuaire": annuaire, "essais_annuaire": essais_annuaire,
        "minutes_annuaire": minutes_annuaire,
    })
