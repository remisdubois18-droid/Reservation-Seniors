"""E-mails créés par l'administration (Régler les e-mails → Créer un e-mail) : création, réglages, texte, suppression.

Les règles (mise en service, historique des envois, file d'envoi, journal) et l'envoi lui-même sont dans
core/services/emails_automatiques.py.
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from administration.forms import EmailAutomatiqueForm
from core.decorators import exige
from core.models import EmailAutomatique, Parametres
from core.permissions import est_administrateur
from core.services import emails_automatiques


def _section(request):
    request.section = "administration"


@exige(lambda d: d.peut_gerer_parametres())
def email_automatique(request, uuid=None):
    _section(request)
    instance = get_object_or_404(EmailAutomatique, uuid=uuid) if uuid else None
    # Relevé avant que le formulaire ne modifie l'e-mail : le journal dit ce qui change.
    avant = emails_automatiques.etat(instance)
    parametres = Parametres.charger()
    form = EmailAutomatiqueForm(request.POST or None, instance=instance, adresse_service=parametres.adresse_service,
                                administrateur=est_administrateur(request.user))
    if request.method == "POST" and form.is_valid():
        email = emails_automatiques.enregistrer(request, form.save(commit=False), avant, form.save_m2m)
        if instance is None:
            messages.success(request, f"E-mail « {email.nom} » créé." + (
                "" if email.actif else " Il n’est pas envoyé tant que « Envoyer cet e-mail » n’est pas coché."))
        else:
            messages.success(request, f"E-mail « {email.nom} » enregistré.")
        return redirect("administration:emails")
    reperes = [(r, emails_automatiques.AIDE_REPERES[r]) for r in emails_automatiques.REPERES]
    contexte = {
        "form": form,
        "email": instance,
        "reperes": reperes,
        "retard_max": emails_automatiques.RETARD_MAX.days,
    }
    if instance is not None:
        contexte["quand"] = emails_automatiques.quand(instance)
        contexte["apercu"] = emails_automatiques.apercu(instance)
    return render(request, "administration/email_automatique.html", contexte)


@require_POST
@exige(lambda d: d.peut_gerer_parametres())
def email_automatique_supprimer(request, uuid):
    email = get_object_or_404(EmailAutomatique, uuid=uuid)
    nom = email.nom
    emails_automatiques.supprimer(request, email)
    messages.success(request, f"E-mail « {nom} » supprimé. Ceux déjà partis restent visibles dans le suivi des "
                              "e-mails.")
    return redirect("administration:emails")
