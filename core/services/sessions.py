"""Sessions ouvertes des agents : liste, et fermeture de toutes les sessions d'un compte (DRO-04, DRO-10).

Un seul mécanisme, valable pour tous les modes de connexion (local, annuaire, Microsoft) :
- chaque compte a un numéro de version des sessions (Agent.version_session), recopié dans la session à la connexion
  (accounts.services.terminer_connexion) ;
- core.middleware.est_connecte compare les deux à chaque requête : une session ouverte avec un autre numéro est
  fermée aussitôt (nouvelle connexion demandée) ;
- fermer_toutes_les_sessions augmente le numéro. Elle est appelée à la désactivation, à la réinitialisation de la
  double authentification ou du mot de passe, au changement d'adresse e-mail, de mode de connexion ou à la perte de
  droits, et par le bouton « Fermer toutes les sessions » de la fiche du collègue. Elle retire aussi la
  reconnaissance des appareils du compte (accounts/appareils.py : l'empreinte du compte contient ce numéro).

Les lignes SessionAgent ne servent qu'à montrer les sessions (date, dernière activité, adresse IP, appareil) : elles
sont effacées à la déconnexion, à l'expiration et à la fermeture, et ne survivent jamais à la durée d'une session.
"""

import datetime as dt
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import F

from core import journal, timeutils
from core.journal import C
from core.models import Agent, Parametres, SessionAgent

SESSION_VERSION = "version_session"
SESSION_CLE = "cle_session_agent"


def version_de(request):
    return request.session.get(SESSION_VERSION, 0)


def session_a_jour(request, agent):
    """Vrai si la session a été ouverte avec le numéro de version actuel du compte."""
    return version_de(request) == agent.version_session


def resume_appareil(user_agent):
    """« Chrome sur Android », « Safari sur iPad »… : seulement ce qu'il faut pour reconnaître l'appareil."""
    ua = (user_agent or "")[:400]
    systeme = next((nom for cle, nom in (
        ("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"), ("Windows", "Windows"),
        ("Macintosh", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux"),
    ) if cle in ua), "")
    navigateur = next((nom for cle, nom in (
        ("Edg/", "Edge"), ("Firefox/", "Firefox"), ("FxiOS", "Firefox"), ("SamsungBrowser", "Samsung Internet"),
        ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
    ) if cle in ua), "")
    if navigateur and systeme:
        return f"{navigateur} sur {systeme}"
    return navigateur or systeme or "Appareil inconnu"


def enregistrer(request, agent, sans_code=False):
    """À la connexion : numéro de version dans la session, et ligne SessionAgent pour la liste des sessions."""
    request.session[SESSION_VERSION] = agent.version_session
    maintenant = timeutils.now()
    ligne = SessionAgent.objects.create(
        agent=agent, version=agent.version_session, ouverte_le=maintenant, derniere_activite=maintenant,
        ip=request.client_ip,
        appareil=resume_appareil(request.META.get("HTTP_USER_AGENT")), sans_code=sans_code,
    )
    request.session[SESSION_CLE] = str(ligne.cle)
    SessionAgent.objects.filter(ouverte_le__lt=maintenant - dt.timedelta(seconds=settings.SESSION_COOKIE_AGE)).delete()
    return ligne


def _cle(request):
    try:
        return uuid.UUID(str(request.session.get(SESSION_CLE, "")))
    except ValueError:
        return None


def noter_activite(request):
    """Dernière activité de la session (appelé au plus une fois par minute, core.middleware.IdleTimeoutMiddleware)."""
    cle = _cle(request)
    if cle is not None:
        SessionAgent.objects.filter(cle=cle).update(derniere_activite=timeutils.now(), ip=request.client_ip)


def retirer(request):
    """Déconnexion ou expiration : la ligne de cette session disparaît de la liste."""
    cle = _cle(request)
    if cle is not None:
        SessionAgent.objects.filter(cle=cle).delete()


def sessions_ouvertes(agent):
    """Sessions encore valables du compte, la plus récemment active d'abord."""
    maintenant = timeutils.now()
    inactivite = dt.timedelta(minutes=Parametres.charger().inactivite_minutes)
    return list(SessionAgent.objects.filter(
        agent=agent, version=agent.version_session,
        ouverte_le__gte=maintenant - dt.timedelta(seconds=settings.SESSION_COOKIE_AGE),
        derniere_activite__gte=maintenant - inactivite,
    ))


@transaction.atomic
def fermer_toutes_les_sessions(agent, par=None, motif="", garder=None):
    """Ferme toutes les sessions du compte, sur tous les appareils, quel que soit le mode de connexion, et retire la
    reconnaissance de ses appareils. `par` : requête ou agent qui le demande (None : tâche du serveur) ; `motif` :
    texte du journal ; `garder` : requête dont la session reste ouverte (changement de son propre mot de passe).
    Renvoie le nombre de sessions qui étaient ouvertes."""
    nombre = len(sessions_ouvertes(agent))
    Agent.objects.filter(pk=agent.pk).update(version_session=F("version_session") + 1)
    agent.version_session = Agent.objects.values_list("version_session", flat=True).get(pk=agent.pk)
    lignes = SessionAgent.objects.filter(agent=agent)
    if garder is not None:
        garder.session[SESSION_VERSION] = agent.version_session
        cle = _cle(garder)
        if cle is not None:
            lignes = lignes.exclude(cle=cle)
            SessionAgent.objects.filter(cle=cle).update(version=agent.version_session)
            nombre = max(nombre - 1, 0)
    lignes.delete()
    if nombre or par is not None:
        journal.noter(par, C.CONNEXION, "sessions_fermees",
                      f"Sessions fermées{f' ({motif})' if motif else ''}", cible_agent=agent,
                      details={"sessions_ouvertes": nombre})
    return nombre
