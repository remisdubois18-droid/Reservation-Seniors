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
collègue a fait une connexion complète depuis moins de 90 jours (tablette_reconnue). Sur cette tablette, ce compte
reçoit la même protection : ni la suspension de son compte, ni la limite par adresse, ni le frein global ; seuls ses
échecs sont comptés, sous le plafond de la tablette (mode TABLETTE).

Ce que le cookie ne change PAS : le mot de passe et la double authentification restent exigés à chaque connexion ;
la suspension d'un compte de l'annuaire après ses mots de passe refusés (3 par défaut, réglable dans « Sécurité des
connexions ») s'applique à tous.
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


def _plafond_atteint(request, agent, appareil, maintenant, en_plus=0):
    """`en_plus` : l'essai en cours, s'il n'est pas encore enregistré."""
    essais = EssaiAppareil.objects.filter(appareil=appareil)
    quart = essais.filter(le__gte=maintenant - QUART_D_HEURE).count() + en_plus
    jour = essais.filter(le__gte=maintenant - JOUR).count() + en_plus
    if quart == ESSAIS_PAR_QUART_D_HEURE + 1 or jour == ESSAIS_PAR_JOUR + 1:
        journal.noter(None, C.CONNEXION, "appareil_plafond",
                      "Appareil reconnu : trop d’essais, il est traité comme un appareil inconnu", cible_agent=agent,
                      details={"ip": request.client_ip})
    return quart > ESSAIS_PAR_QUART_D_HEURE or jour > ESSAIS_PAR_JOUR


def _compter_essai(request, agent, appareil):
    """Compte un essai de l'appareil (avant toute vérification) ; vrai s'il reste dans les deux plafonds."""
    maintenant = timeutils.now()
    EssaiAppareil.objects.create(appareil=appareil, le=maintenant)
    EssaiAppareil.objects.filter(le__lt=maintenant - JOUR).delete()
    return not _plafond_atteint(request, agent, appareil, maintenant)


def _dans_les_plafonds(request, agent, appareil):
    """Vrai si l'appareil n'a pas dépassé ses plafonds (sans compter d'essai : les échecs seront comptés)."""
    return not _plafond_atteint(request, agent, appareil, timeutils.now(), en_plus=1)


# Modes d'un appareil reconnu pour un compte (gardés pour la requête, et pour l'étape du code dans la session).
PROPRIETAIRE = "proprietaire"  # le compte qui s'est connecté complètement sur cet appareil
TABLETTE = "tablette"  # compte sans double authentification exigée, sur une tablette reconnue (AUT-04)
SESSION_ETAPE = "pre_mfa_appareil"  # étape du code : l'essai de cette connexion est déjà compté


def _mode(request, agent):
    """(mode, clé de comptage) de cet appareil pour ce compte, ou (None, None)."""
    contenu = _contenu(request)
    if contenu is None or agent is None or not agent.is_active:
        return None, None
    if _valable_pour(contenu, agent):
        return PROPRIETAIRE, contenu["n"]
    from core.permissions import double_authentification_exigee

    if contenu["u"] != agent.pk and not double_authentification_exigee(agent):
        proprietaire = Agent.objects.filter(pk=contenu["u"], is_active=True).first()
        if _valable_pour(contenu, proprietaire):
            return TABLETTE, f"t-{contenu['n']}"
    return None, None


def reconnu(request, agent):
    """Vrai si la requête vient d'un appareil reconnu pour CE compte, dans ses plafonds d'essais :
    - appareil où ce compte s'est connecté complètement : à l'étape du mot de passe, un essai est COMPTÉ d'avance
      (avant toute vérification) ; à l'étape du code de la même connexion, rien de plus n'est compté d'avance, mais
      chaque code faux l'est (noter_echec) ;
    - compte limité au pointage, sans code, sur une tablette reconnue (AUT-04) : seuls les échecs comptent, sous un
      plafond propre à la tablette (une tablette partagée par plusieurs animateurs n'épuise pas ses essais).
    La réponse est gardée pour le reste de la requête."""
    if request is None or agent is None or not agent.pk:
        return False
    memoire = _memoire(request)
    if agent.pk not in memoire:
        mode, cle = _mode(request, agent)
        if mode == PROPRIETAIRE and request.session.get(SESSION_ETAPE) != agent.pk:
            ok = _compter_essai(request, agent, cle)
        elif mode is not None:
            ok = _dans_les_plafonds(request, agent, cle)
        else:
            ok = False
        memoire[agent.pk] = (mode, cle) if ok else (None, None)
    return memoire[agent.pk][0] is not None


def noter_echec(request, agent):
    """Échec (mot de passe ou code) sur un appareil reconnu : compté pour l'appareil (sauf le mot de passe du
    propriétaire, déjà compté d'avance par reconnu)."""
    mode, cle = _memoire(request).get(agent.pk, (None, None))
    deja_compte = mode == PROPRIETAIRE and request.session.get(SESSION_ETAPE) != agent.pk
    if mode is not None and not deja_compte:
        EssaiAppareil.objects.create(appareil=cle, le=timeutils.now())


def marquer_etape(request, agent):
    """Mot de passe juste sur l'appareil du compte : l'étape du code de cette connexion ne compte pas d'essai d'avance
    (chaque code faux, lui, est compté)."""
    if _memoire(request).get(agent.pk, (None, None))[0] == PROPRIETAIRE:
        request.session[SESSION_ETAPE] = agent.pk


def agent_reconnu(request, email):
    """Compte de l'adresse tapée si cet appareil est reconnu pour lui (et dans ses plafonds), sinon None. Aucune
    lecture en base sans cookie : une adresse sans compte et une adresse avec compte coûtent la même chose."""
    if _contenu(request) is None:
        return None
    agent = Agent.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    return agent if reconnu(request, agent) else None


def tablette_reconnue(request):
    """Vrai si un collègue a fait une connexion complète sur cet appareil (cookie valable, compte toujours actif et
    inchangé). Appelée seulement après un mot de passe juste : elle ne compte pas d'essai."""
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
