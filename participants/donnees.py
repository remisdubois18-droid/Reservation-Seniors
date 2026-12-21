"""Page « Mes données personnelles » du lien personnel (version 1.4.2), comme dans l'outil du conservatoire.

La personne qui a ouvert le lien de ses e-mails voit ce que le service garde sur elle, ses demandes déjà envoyées,
et peut demander une copie de ses données, la correction d'une information, leur effacement ou la limitation de leur
utilisation, ou s'y opposer (core/services/demandes_donnees.py). Rien n'est modifié dans sa fiche : le DPO (ou
l'administrateur) traite la demande depuis l'administration.

Elle reste ouverte pour une fiche désactivée (non anonymisée) et même si l'annulation par lien est désactivée : le
droit sur ses données n'en dépend pas. Mêmes protections que la page d'annulation (participants/annulation.py) :
jeton relu à chaque requête, essais de jetons faux limités par adresse IP, formulaire protégé contre la
falsification de requête, ni cache ni référent ; en plus, cinq demandes par heure et par fiche au plus.
"""

from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core import security, timeutils
from core.models import Parametres, Participant
from core.services import annulation, demandes_donnees
from participants.annulation import ANNULATION, _rendu, _uuid
from participants.forms import DemandeDonneesForm

ENVOYEE = ("Votre demande est envoyée au {service}. Il vous répondra au plus tard le {date:%d/%m/%Y}, par e-mail "
           "ou par téléphone.")
DEJA = ("Vous avez déjà envoyé cette demande le {date:%d/%m/%Y}. Elle est en cours de traitement : le {service} "
        "vous répondra.")
TROP = "Vous avez envoyé plusieurs demandes en peu de temps. Réessayez dans une heure."

AIDES = {
    demandes_donnees.Type.COPIE: "Le service vous remet tout ce qu’il garde sur vous.",
    demandes_donnees.Type.CORRECTION: "Par exemple un nom mal écrit, ou un numéro de téléphone qui a changé.",
    demandes_donnees.Type.EFFACEMENT: "Vos informations sont effacées : il ne reste que des statistiques sans nom. "
                                      "Vos inscriptions à venir sont annulées.",
    demandes_donnees.Type.LIMITATION: "Le service garde vos informations mais ne s’en sert plus : plus d’e-mail, "
                                      "plus de nouvelle inscription, jusqu’à ce que vous le redemandiez.",
    demandes_donnees.Type.OPPOSITION: "Vous ne voulez plus que le service utilise vos informations. Dites-nous "
                                      "pourquoi dans les précisions : le service étudie votre demande et vous répond.",
}


def _participant(jeton):
    """Fiche non anonymisée du jeton, même désactivée : ses données sont gardées, la personne garde ses droits sur
    elles. (L'annulation, elle, demande une fiche active et l'annulation par lien activée.)"""
    if not jeton or not annulation.FORMAT_JETON.fullmatch(jeton):
        return None
    return Participant.objects.filter(jeton_annulation=jeton, anonymise_le__isnull=True).first()


@require_http_methods(["GET", "POST"])
def page(request, jeton):
    if security.ip_bloquee(request.client_ip, ANNULATION):
        return _rendu(request, "participants/annulation/invalide.html", {"trop_d_essais": True}, status=429)
    participant = _participant(jeton)
    if participant is None:
        security.noter_echec_ip(request.client_ip, ANNULATION)
        return _rendu(request, "participants/annulation/invalide.html", {}, status=404)
    parametres = Parametres.charger()
    adresse = reverse("annulation:donnees", args=[jeton])
    form = DemandeDonneesForm(request.POST or None)
    if request.method == "POST":
        if demandes_donnees.trop_de_demandes(participant):
            return redirect(f"{adresse}?trop=1")
        if form.is_valid():
            demande, creee = demandes_donnees.soumettre(participant, form.cleaned_data["type"],
                                                         form.cleaned_data["precisions"])
            # Résultat affiché par une simple adresse : le retour arrière du navigateur ne renvoie pas la demande.
            return redirect(f"{adresse}?{'envoyee' if creee else 'deja'}={demande.uuid}")
    annonce = None
    if request.GET.get("trop"):
        annonce = ("r", TROP)
    else:
        for cle in ("envoyee", "deja"):
            choisie = _uuid(request.GET.get(cle))
            demande = participant.demandes_donnees.filter(uuid=choisie).first() if choisie else None
            if demande is not None:
                texte = (ENVOYEE.format(service=parametres.nom_service,
                                        date=demandes_donnees.repondre_avant(demande.recue_le)) if cle == "envoyee"
                         else DEJA.format(service=parametres.nom_service,
                                          date=demande.recue_le.astimezone(timeutils.PARIS)))
                annonce = ("g", texte)
    envoyees = [{"libelle": d.get_type_display(), "recue_le": d.recue_le, "traitee_le": d.traitee_le,
                 "repondre_avant": demandes_donnees.repondre_avant(d.recue_le)}
                for d in demandes_donnees.de_la_personne(participant)]
    choisi = form["type"].value() or ""
    choix = [{"valeur": valeur, "libelle": libelle, "aide": AIDES[valeur], "id": f"id_type_{rang}",
              "coche": choisi == valeur}
             for rang, (valeur, libelle) in enumerate(form.fields["type"].choices)]
    return _rendu(request, "participants/annulation/donnees.html", {
        "participant": participant, "jeton": jeton, "form": form, "choix": choix, "envoyees": envoyees,
        "annonce": annonce,
        "conservation_mois": parametres.conservation_participants_mois,
    }, status=400 if form.errors else 200)
