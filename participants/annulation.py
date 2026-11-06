"""Page publique (sans compte) où une personne annule sa venue avec le lien personnel de ses e-mails.

Sécurité : jeton aléatoire de 256 bits, essais de jetons faux limités par adresse IP (compteur séparé de celui de
la connexion), aucune annulation sur un simple affichage (les logiciels de messagerie ouvrent parfois les liens
d'eux-mêmes) : il faut confirmer par un formulaire protégé contre la falsification de requête. Ni cache, ni
indexation ; seule l'origine du site sert de référent ; jeton masqué dans les journaux (core/logs.py).
"""

import uuid as uuid_module

from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core import security
from core.models import Inscription, Parametres, TentativeConnexion
from core.services import annulation

ANNULATION = TentativeConnexion.Objet.ANNULATION


def _rendu(request, gabarit, contexte, status=200):
    parametres = Parametres.charger()
    reponse = render(request, gabarit, {"service": parametres.nom_service, "page_publique": True, **contexte},
                     status=status)
    reponse["Cache-Control"] = "no-store"
    # « strict-origin » : le navigateur n'envoie que l'origine du site (jamais l'adresse avec le jeton) comme
    # référent, y compris pour les fichiers statiques ; et il envoie l'en-tête Origin réel à la confirmation, que la
    # protection contre la falsification de requête exige (« no-referrer » ferait envoyer « Origin: null », refusé).
    reponse["Referrer-Policy"] = "strict-origin"
    return reponse


def _uuid(valeur):
    try:
        return uuid_module.UUID(str(valeur))
    except ValueError:
        return None


@require_http_methods(["GET", "POST"])
def page(request, jeton):
    if security.ip_bloquee(request.client_ip, ANNULATION):
        return _rendu(request, "participants/annulation/invalide.html", {"trop_d_essais": True}, status=429)
    participant = annulation.participant_du_jeton(jeton)
    if participant is None:
        security.noter_echec_ip(request.client_ip, ANNULATION)
        return _rendu(request, "participants/annulation/invalide.html", {}, status=404)
    if not Parametres.charger().annulation_par_lien:
        return _rendu(request, "participants/annulation/invalide.html", {"indisponible": True})
    annulables = annulation.inscriptions_annulables(participant)
    contexte = {"participant": participant, "annulables": annulables, "jeton": jeton}
    # Étape de confirmation affichée par une simple adresse (?confirmer=…) : le retour arrière du navigateur après
    # l'annulation ne redemande pas un envoi de formulaire. Seul l'envoi « Oui, j'annule » change quelque chose.
    a_confirmer = request.POST.get("inscription") if request.method == "POST" else request.GET.get("confirmer")
    if a_confirmer is not None:
        choisie = _uuid(a_confirmer)
        inscription = next((i for i in annulables if i.uuid == choisie), None)
        if inscription is None:
            contexte["erreur"] = "Cette venue ne peut plus être annulée en ligne (déjà annulée, ou séance commencée)."
            return _rendu(request, "participants/annulation/page.html", contexte)
        if request.method != "POST" or request.POST.get("confirme") != "1":
            contexte.update({"inscription": inscription, "consequence": annulation.consequence(inscription),
                             "delai": Parametres.charger().delai_retrait_heures})
            return _rendu(request, "participants/annulation/confirmer.html", contexte)
        try:
            annulation.annuler(participant, inscription)
        except annulation.AnnulationImpossible as erreur:
            contexte["erreur"] = erreur.message
            return _rendu(request, "participants/annulation/page.html", contexte)
        return redirect(f"{reverse('annulation:page', args=[jeton])}?annulee={inscription.uuid}")
    choisie = _uuid(request.GET.get("annulee"))
    if choisie is not None:
        contexte["annulee"] = (
            participant.inscriptions.filter(uuid=choisie, statut=Inscription.Statut.RETIRE,
                                            retire_par_la_personne=True)
            .select_related("seance__activite", "seance__lieu")
            .first()
        )
    return _rendu(request, "participants/annulation/page.html", contexte)
