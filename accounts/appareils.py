"""« Appareil reconnu » : le blocage d'un compte ne doit pas pouvoir être provoqué par n'importe qui (AUT-02).

Le problème : quelques mots de passe faux, tapés par n'importe qui connaissant l'adresse e-mail d'un agent, suspendent
son compte (accounts/services.py) ; et 20 échecs depuis une adresse IP bloquent cette adresse, celle de toute la
mairie si l'attaque vient de son réseau. Le verrouillage reste indispensable contre la force brute ; il ne doit plus
gêner l'agent sur l'appareil qu'il utilise d'habitude. Même principe que Rendevo (OWASP, « Slow Down Online Guessing
Attacks with Device Cookies ») :

- après une connexion COMPLÈTE (mot de passe ET double authentification : accounts.services.terminer_connexion, pas
  une connexion sans code), le navigateur reçoit un cookie signé « seniors_appareil » (90 jours, HttpOnly,
  SameSite=Lax pour être lu au retour de Microsoft, limité à /connexion/). Il désigne ce compte et cet appareil,
  sans aucun secret de l'agent ;
- un essai fait AVEC ce cookie, pour CE compte, échappe à la suspension du compte, à la limite par adresse IP et au
  frein global (core/security.py). En échange, chaque essai de l'appareil (réussi ou non) est compté D'AVANCE, avant
  toute vérification : au plus ESSAIS_PAR_QUART_D_HEURE par quart d'heure et ESSAIS_PAR_JOUR par jour. Au-delà,
  l'appareil redevient un inconnu : les règles ordinaires s'appliquent (un voleur du cookie n'obtient pas plus
  d'essais qu'un inconnu) ;
- un essai SANS ce cookie (cas de tout attaquant, qui n'a jamais réussi de connexion complète) suit les règles
  ordinaires.

Le cookie meurt seul quand le compte change : mot de passe, double authentification activée ou réinitialisée, mode de
connexion, identifiant de l'annuaire ou de Microsoft, adresse e-mail, numéro de version des sessions (« Fermer toutes
les sessions », désactivation : core/services/sessions.py), ou SECRET_KEY changée. La déconnexion ne le supprime
pas : il désigne l'appareil, pas la session. Un seul compte par navigateur (le dernier connecté complètement).

Tablette reconnue (AUT-04) : un profil limité au pointage dont la double authentification est facultative ne se
connecte sans code que depuis le réseau de la collectivité ou depuis un appareil reconnu, c'est-à-dire où un
collègue a fait une connexion complète depuis moins de 90 jours (tablette_reconnue).

Ce que le cookie ne change PAS : le mot de passe et la double authentification restent exigés à chaque connexion ;
le verrouillage du compte dans l'annuaire de la collectivité (3 échecs) s'applique à tous.
"""

import datetime as dt
import secrets

from django.conf import settings
from django.core import signing
from django.utils.crypto import constant_time_compare, salted_hmac

from core import journal, timeutils
from core.journal import C
from core.models import Agent, EssaiAppareil

NOM_COOKIE = "seniors_appareil"
CHEMIN_COOKIE = "/connexion/"
DUREE_COOKIE = 90 * 24 * 3600
SEL = "seniors.appareil"
ESSAIS_PAR_QUART_D_HEURE = 10
ESSAIS_PAR_JOUR = 30
QUART_D_HEURE = dt.timedelta(minutes=15)
JOUR = dt.timedelta(days=1)

# Attribut de la requête : cookie à poser sur la réponse (AppareilReconnuMiddleware).
A_POSER = "_seniors_cookie_appareil"


def empreinte(agent):
    """Empreinte de l'état du compte : elle change, et invalide le cookie, si un élément sensible change."""
    active = agent.totp_confirme_le.isoformat() if agent.totp_confirme_le else ""
    etat = "|".join([str(agent.pk), agent.password or "", active, agent.mode_connexion, agent.identifiant_externe,
                     agent.email.lower(), str(agent.version_session)])
    return salted_hmac(SEL, etat, algorithm="sha256").hexdigest()[:32]


def reconnaitre(request, agent):
    """Après une connexion complète : un cookie neuf (nouvel identifiant d'appareil) sera posé sur la réponse."""
    contenu = {"u": agent.pk, "n": secrets.token_urlsafe(16), "f": empreinte(agent)}
    setattr(request, A_POSER, signing.dumps(contenu, salt=SEL, compress=False))
    _memoire(request).clear()


def _memoire(request):
    memoire = getattr(request, "_seniors_appareils", None)
    if memoire is None:
        memoire = {}
        request._seniors_appareils = memoire
    return memoire


def _contenu(request):
    valeur = request.COOKIES.get(NOM_COOKIE)
    if not valeur or len(valeur) > 500:
        return None
    try:
        contenu = signing.loads(valeur, salt=SEL, max_age=DUREE_COOKIE)
    except signing.BadSignature:  # signature fausse ou cookie trop ancien (SignatureExpired en hérite)
        return None
    types = (("u", int), ("n", str), ("f", str))
    if not isinstance(contenu, dict) or not all(isinstance(contenu.get(k), t) for k, t in types):
        return None
    return contenu


def _valable_pour(contenu, agent):
    return (contenu is not None and agent is not None and agent.is_active and contenu["u"] == agent.pk
            and constant_time_compare(contenu["f"], empreinte(agent)))


def _compter_essai(request, agent, appareil):
    """Compte un essai de l'appareil ; vrai s'il reste dans les deux plafonds. Note le dépassement au journal."""
    maintenant = timeutils.now()
    EssaiAppareil.objects.create(appareil=appareil, le=maintenant)
    essais = EssaiAppareil.objects.filter(appareil=appareil)
    quart = essais.filter(le__gte=maintenant - QUART_D_HEURE).count()
    jour = essais.filter(le__gte=maintenant - JOUR).count()
    EssaiAppareil.objects.filter(le__lt=maintenant - JOUR).delete()
    if quart == ESSAIS_PAR_QUART_D_HEURE + 1 or jour == ESSAIS_PAR_JOUR + 1:
        journal.noter(None, C.CONNEXION, "appareil_plafond",
                      "Appareil reconnu : trop d’essais, il est traité comme un appareil inconnu", cible_agent=agent,
                      details={"ip": request.client_ip})
    return quart <= ESSAIS_PAR_QUART_D_HEURE and jour <= ESSAIS_PAR_JOUR


def reconnu(request, agent):
    """Vrai si la requête vient d'un appareil reconnu pour CE compte, dans ses plafonds d'essais.

    Le premier appel d'une requête pour un appareil valable COMPTE un essai (avant toute vérification du mot de passe
    ou du code) ; la réponse est gardée pour le reste de la requête."""
    if request is None or agent is None or not agent.pk:
        return False
    memoire = _memoire(request)
    if agent.pk not in memoire:
        contenu = _contenu(request)
        memoire[agent.pk] = _valable_pour(contenu, agent) and _compter_essai(request, agent, contenu["n"])
    return memoire[agent.pk]


def agent_reconnu(request, email):
    """Compte de l'adresse tapée si cet appareil est reconnu pour lui (et dans ses plafonds), sinon None. Aucune
    lecture en base sans cookie : une adresse sans compte et une adresse avec compte coûtent la même chose."""
    contenu = _contenu(request)
    if contenu is None:
        return None
    agent = Agent.objects.filter(pk=contenu["u"], is_active=True).first()
    if agent is None or agent.email.lower() != (email or "").strip().lower():
        return None
    return agent if reconnu(request, agent) else None


def tablette_reconnue(request):
    """Vrai si un collègue a fait une connexion complète sur cet appareil (cookie valable, compte toujours actif et
    inchangé). Appelée seulement après un mot de passe juste : elle ne compte pas d'essai (une tablette partagée par
    plusieurs animateurs n'épuise pas le plafond de l'appareil)."""
    contenu = _contenu(request)
    if contenu is None:
        return False
    return _valable_pour(contenu, Agent.objects.filter(pk=contenu["u"], is_active=True).first())


class AppareilReconnuMiddleware:
    """Pose sur la réponse le cookie préparé par reconnaitre()."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        valeur = getattr(request, A_POSER, None)
        if valeur:
            response.set_cookie(NOM_COOKIE, valeur, max_age=DUREE_COOKIE, path=CHEMIN_COOKIE,
                                secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite="Lax")
        return response
