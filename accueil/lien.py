"""Pages publiques (sans compte) du lien de pointage d'un intervenant extérieur : /pointage/<jeton>/.

Mêmes protections que la page d'annulation des participants : jeton de 256 bits, essais de jetons faux limités par
adresse IP (compteur séparé ; un lien valable fonctionne toujours), formulaires protégés contre la falsification de
requête, ni cache ni référent ni indexation, jeton masqué dans les journaux. Seulement les séances du jour des
activités de l'intervenant, et les prénoms et noms de leurs inscrits.
"""

import uuid as uuid_module

from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core import security, timeutils
from core.models import Parametres, TentativeConnexion
from core.services import lien_pointage, pointage

POINTAGE = TentativeConnexion.Objet.POINTAGE


def _rendu(request, gabarit, contexte, status=200):
    reponse = render(request, gabarit, {"service": Parametres.charger().nom_service, **contexte}, status=status)
    reponse["Cache-Control"] = "no-store"
    reponse["Referrer-Policy"] = "strict-origin"
    return reponse


def _intervenant(request, jeton, noter_utilisation=False):
    """(intervenant, réponse d'erreur) : l'un des deux est None."""
    # Jeton cherché d'abord : un lien valable fonctionne toujours ; seuls les jetons faux sont refusés pour trop
    # d'essais (audit du 21 décembre 2026, PUB-06).
    intervenant = lien_pointage.intervenant_du_jeton(jeton, noter_utilisation)
    if intervenant is None:
        reseau = security.reseau_de(request.client_ip)  # IPv6 : tout le /64 d'un abonné compte pour un
        if security.ip_bloquee(reseau, POINTAGE):
            return None, _rendu(request, "accueil/lien/invalide.html", {"trop_d_essais": True}, status=429)
        security.noter_echec_ip(reseau, POINTAGE)
        return None, _rendu(request, "accueil/lien/invalide.html", {}, status=404)
    return intervenant, None


@require_http_methods(["GET"])
def accueil(request, jeton):
    intervenant, erreur = _intervenant(request, jeton)
    if erreur:
        return erreur
    seances = list(lien_pointage.seances_du_jour(intervenant))
    for seance in seances:
        seance.feuille_faite = pointage.feuille_de(seance)
        seance.ouverte = pointage.ouvert(seance)
    return _rendu(request, "accueil/lien/accueil.html", {"intervenant": intervenant, "seances": seances,
                                                         "jeton": jeton, "aujourdhui": timeutils.today()})


def _compteurs(feuille):
    return {"feuille": feuille, "nb_presents": feuille.lignes.filter(present=True).count(),
            "nb_absents": feuille.lignes.filter(present=False).count()}


def _presences(request, inscrits):
    return {i.participant_id: request.POST.get(f"etat-{i.participant.uuid}") != "absent" for i in inscrits}


@require_http_methods(["GET", "POST"])
def seance(request, jeton, uuid):
    intervenant, erreur = _intervenant(request, jeton, noter_utilisation=True)
    if erreur:
        return erreur
    try:
        choisie = uuid_module.UUID(str(uuid))
    except ValueError:
        choisie = None
    seance = next((s for s in lien_pointage.seances_du_jour(intervenant) if s.uuid == choisie), None)
    contexte = {"intervenant": intervenant, "jeton": jeton, "seance": seance}
    if seance is None:
        return _rendu(request, "accueil/lien/accueil.html", {
            **contexte, "seances": list(lien_pointage.seances_du_jour(intervenant)), "aujourdhui": timeutils.today(),
            "erreur": "Cette séance ne fait pas partie de vos séances du jour."}, status=404)
    feuille = pointage.feuille_de(seance)
    if feuille is not None:
        return _rendu(request, "accueil/lien/seance.html", {**contexte, **_compteurs(feuille)})
    if not pointage.ouvert(seance):
        return _rendu(request, "accueil/lien/seance.html", {**contexte, "pas_ouvert": True})
    inscrits = pointage.inscrits_a_pointer(seance)
    if request.method == "POST":
        presences = _presences(request, inscrits)
        for inscription in inscrits:
            inscription.present = presences[inscription.participant_id]
        if request.POST.get("confirme") == "1":
            try:
                lien_pointage.pointer(intervenant, seance, presences)
            except pointage.ErreurPointage as probleme:
                feuille = pointage.feuille_de(seance)
                if probleme.code == "deja_valide" and feuille is not None:
                    return _rendu(request, "accueil/lien/seance.html", {
                        **contexte, **_compteurs(feuille),
                        "erreur": "Ce pointage vient d’être validé par quelqu’un d’autre : il n’a pas été remplacé."})
                return _rendu(request, "accueil/lien/accueil.html", {
                    **contexte, "seances": list(lien_pointage.seances_du_jour(intervenant)),
                    "aujourdhui": timeutils.today(), "erreur": probleme.message})
            return redirect("lien_pointage:seance", jeton=jeton, uuid=seance.uuid)
        if request.POST.get("modifier") != "1":
            absents = [i for i in inscrits if not i.present]
            return _rendu(request, "accueil/lien/confirmer.html", {
                **contexte, "inscrits": inscrits, "absents": absents, "nb_presents": len(inscrits) - len(absents)})
    else:
        for inscription in inscrits:
            inscription.present = True  # présent par défaut, comme le pointage des agents
    return _rendu(request, "accueil/lien/seance.html", {**contexte, "inscrits": inscrits})
