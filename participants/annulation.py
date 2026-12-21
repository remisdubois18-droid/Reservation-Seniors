"""Page publique (sans compte) où une personne annule sa venue avec le lien personnel de ses e-mails.

Sécurité : jeton de 256 bits (seule son empreinte est en base), à durée limitée, échangé contre une session à
l'ouverture puis retiré de l'adresse (core/services/lien_personnel.py) ; essais de jetons faux limités par adresse IP
(compteur séparé de celui de la connexion ; un lien valable s'ouvre toujours) ; aucune annulation sur un simple
affichage (les logiciels de messagerie ouvrent parfois les liens d'eux-mêmes) : il faut confirmer par un formulaire
protégé contre la falsification de requête. Ni cache, ni indexation ; seule l'origine du site sert de référent ; jeton
masqué dans les journaux (core/logs.py).
"""

import uuid as uuid_module
from functools import wraps

from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from core import security
from core.models import Inscription, Parametres, TentativeConnexion
from core.services import annulation, lien_personnel

ANNULATION = TentativeConnexion.Objet.ANNULATION
AUTRE_PERSONNE = ("Cette page concernait une autre personne : un autre lien personnel a été ouvert depuis dans ce "
                  "navigateur. Rien n’a été changé. Rouvrez le lien de votre e-mail pour continuer.")


def _rendu(request, gabarit, contexte, status=200):
    parametres = Parametres.charger()
    reponse = render(request, gabarit, {"service": parametres.nom_service, "page_publique": True, **contexte},
                     status=status)
    reponse["Cache-Control"] = "no-store"
    # « strict-origin » : le navigateur n'envoie que l'origine du site (jamais une adresse avec le jeton) comme
    # référent, y compris pour les fichiers statiques ; et il envoie l'en-tête Origin réel à la confirmation, que la
    # protection contre la falsification de requête exige (« no-referrer » ferait envoyer « Origin: null », refusé).
    reponse["Referrer-Policy"] = "strict-origin"
    return reponse


def _uuid(valeur):
    try:
        return uuid_module.UUID(str(valeur))
    except ValueError:
        return None


def _ouvrir(request, jeton, suite):
    # Le jeton est cherché d'abord : un lien valable s'ouvre toujours, même depuis une adresse IP qui a essayé trop de
    # jetons faux (réseau de la mairie, box partagée…). Seuls les jetons faux sont refusés pour trop d'essais ; le
    # volume des requêtes reste limité par nginx (audit du 21 décembre 2026, PUB-06).
    participant = lien_personnel.participant_du_jeton(jeton)
    if participant is None:
        reseau = security.reseau_de(request.client_ip)  # IPv6 : tout le /64 d'un abonné compte pour un
        if security.ip_bloquee(reseau, ANNULATION):
            return _rendu(request, "participants/annulation/invalide.html", {"trop_d_essais": True}, status=429)
        # Même réponse pour un lien inconnu, remplacé ou expiré : rien n'est révélé.
        security.noter_echec_ip(reseau, ANNULATION)
        return _rendu(request, "participants/annulation/invalide.html", {}, status=404)
    lien_personnel.ouvrir_session(request, participant)
    return redirect(suite)


@require_safe
def ouvrir(request, jeton):
    """GET /annuler/<jeton>/ (adresse des e-mails) : ouvre la session puis redirige vers /annuler/, sans le jeton."""
    return _ouvrir(request, jeton, "annulation:page")


@require_safe
def ouvrir_donnees(request, jeton):
    """GET /annuler/<jeton>/mes-donnees/ : même chose, vers « Mes données »."""
    return _ouvrir(request, jeton, "annulation:donnees")


def session_requise(vue):
    """La vue reçoit la fiche du lien ouvert dans ce navigateur, relue à chaque requête ; sinon page d'explication."""

    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        participant, raison = lien_personnel.participant_de_la_session(request)
        if participant is None:
            cas = {"sans_lien": True} if raison == "absente" else {"expiree": True}
            return _rendu(request, "participants/annulation/invalide.html", cas, status=403)
        if request.method == "POST" and _uuid(request.POST.get("personne")) != participant.uuid:
            # Formulaire d'un onglet resté ouvert sur la page d'une autre personne (deux liens ouverts dans le même
            # navigateur) : rien n'est fait au nom de la mauvaise personne.
            return _rendu(request, "participants/annulation/invalide.html", {"autre_personne": AUTRE_PERSONNE},
                          status=409)
        return vue(request, participant, *args, **kwargs)

    return enveloppe


@require_http_methods(["GET", "POST"])
@session_requise
def page(request, participant):
    """/annuler/ : séances à venir de la personne, annulation de sa venue."""
    parametres = Parametres.charger()
    if not participant.actif:
        return _rendu(request, "participants/annulation/invalide.html", {}, status=404)
    if not parametres.annulation_par_lien:
        return _rendu(request, "participants/annulation/invalide.html", {"indisponible": True})
    annulables = annulation.inscriptions_annulables(participant)
    contexte = {"participant": participant, "annulables": annulables,
                "valable_jusquau": lien_personnel.valable_jusquau(participant, parametres)}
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
                             "delai": parametres.delai_retrait_heures})
            return _rendu(request, "participants/annulation/confirmer.html", contexte)
        try:
            annulation.annuler(participant, inscription)
        except annulation.AnnulationImpossible as erreur:
            contexte["erreur"] = erreur.message
            return _rendu(request, "participants/annulation/page.html", contexte)
        return redirect(f"{reverse('annulation:page')}?annulee={inscription.uuid}")
    choisie = _uuid(request.GET.get("annulee"))
    if choisie is not None:
        contexte["annulee"] = (
            participant.inscriptions.filter(uuid=choisie, statut=Inscription.Statut.RETIRE,
                                            retire_par_la_personne=True)
            .select_related("seance__activite", "seance__lieu")
            .first()
        )
    return _rendu(request, "participants/annulation/page.html", contexte)
