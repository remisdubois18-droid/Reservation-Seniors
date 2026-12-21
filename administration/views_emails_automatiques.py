"""E-mails créés par l'administration (Régler les e-mails → Créer un e-mail) : création, réglages, texte, suppression.

L'envoi lui-même est fait par core/services/emails_automatiques.py.
"""

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from administration.forms import EmailAutomatiqueForm
from core import journal, timeutils
from core.decorators import exige
from core.journal import C
from core.models import EmailAutomatique, EnvoiAutomatique, Parametres
from core.permissions import est_administrateur
from core.services import emails_automatiques, textes_emails

REGLAGES = ("nom", "moment", "delai", "unite", "destinataires", "portee", "actif", "copie_service")


def _section(request):
    request.section = "administration"


def _etat(email):
    """Réglages lisibles, pour noter au journal ce qui change."""
    etat = {champ: getattr(email, champ) for champ in REGLAGES}
    for champ in ("moment", "unite", "destinataires", "portee"):
        etat[champ] = getattr(email, f"get_{champ}_display")()
    etat["sites"] = ", ".join(sorted(s.nom for s in email.sites.all()))
    etat["activites"] = ", ".join(sorted(a.nom for a in email.activites.all()))
    etat["texte"] = (email.sujet, email.corps)
    return etat


@exige(lambda d: d.peut_gerer_parametres())
def email_automatique(request, uuid=None):
    _section(request)
    instance = get_object_or_404(EmailAutomatique, uuid=uuid) if uuid else None
    avant = _etat(instance) if instance else None
    moment_avant, actif_avant = (instance.moment, instance.actif) if instance else (None, False)
    parametres = Parametres.charger()
    form = EmailAutomatiqueForm(request.POST or None, instance=instance, adresse_service=parametres.adresse_service,
                                administrateur=est_administrateur(request.user))
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            email = form.save(commit=False)
            if instance is None:
                email.cree_par = request.user
            email.modifie_par = request.user
            # Mise en service (création, réactivation, nouveau moment) : « après la séance » ne part que pour les
            # séances dont l'heure d'envoi vient ensuite.
            if email.actif and (instance is None or not actif_avant or moment_avant != email.moment):
                email.actif_depuis = timeutils.now()
            email.save()
            form.save_m2m()
            if instance is not None and moment_avant != email.moment:
                EnvoiAutomatique.objects.filter(email=email).delete()
            if not email.actif:
                emails_automatiques.retirer_de_la_file(email)
            if instance is None:
                # DRO-06 : objet et texte au journal ; avis aux administrateurs et au DPO.
                journal.noter(request, C.PARAMETRES, "email_automatique_cree", f"E-mail « {email.nom} » créé",
                              details={"quand": emails_automatiques.quand(email),
                                       "activites": emails_automatiques.activites_concernees(email),
                                       "envoye": email.actif,
                                       **textes_emails.details_texte(None, None, email.sujet, email.corps)})
                textes_emails.prevenir(request, f"E-mail « {email.nom} » créé", sujet_apres=email.sujet,
                                       texte_apres=email.corps, ou="Administration, Régler les e-mails")
            else:
                apres = _etat(email)
                changes = {champ: [avant[champ], apres[champ]] for champ in apres
                           if champ != "texte" and avant[champ] != apres[champ]}
                if changes:
                    journal.noter(request, C.PARAMETRES, "email_automatique_modifie",
                                  f"Réglages de l’e-mail « {email.nom} » modifiés", details=changes)
                if avant["texte"] != apres["texte"]:
                    (sujet_avant, corps_avant), (sujet_apres, corps_apres) = avant["texte"], apres["texte"]
                    resume = f"Texte de l’e-mail « {email.nom} » modifié"
                    journal.noter(request, C.PARAMETRES, "texte_email_modifie", resume,
                                  details=textes_emails.details_texte(sujet_avant, corps_avant, sujet_apres,
                                                                      corps_apres))
                    textes_emails.prevenir(request, resume, sujet_avant=sujet_avant, texte_avant=corps_avant,
                                           sujet_apres=sujet_apres, texte_apres=corps_apres,
                                           ou="Administration, Régler les e-mails")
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
    with transaction.atomic():
        emails_automatiques.retirer_de_la_file(email)
        journal.noter(request, C.PARAMETRES, "email_automatique_supprime", f"E-mail « {nom} » supprimé",
                      details={"quand": emails_automatiques.quand(email),
                               "activites": emails_automatiques.activites_concernees(email),
                               **textes_emails.details_texte(email.sujet, email.corps, None, None)})
        textes_emails.prevenir(request, f"E-mail « {nom} » supprimé", sujet_avant=email.sujet,
                               texte_avant=email.corps, ou="Administration, Régler les e-mails")
        email.delete()
    messages.success(request, f"E-mail « {nom} » supprimé. Ceux déjà partis restent visibles dans le suivi des "
                              "e-mails.")
    return redirect("administration:emails")
