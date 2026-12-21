"""Intergiciels transverses : adresse IP, en-têtes de sécurité, connexion obligatoire, inactivité."""

from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.functional import SimpleLazyObject

from core import timeutils, voir_comme
from core.models import Parametres
from core.permissions import Droits, double_authentification_exigee
from core.security import client_ip
from core.services import sessions

# Pages accessibles sans être connecté (tout le reste exige un agent actif passé par la double authentification).
# La racine « / » est aussi publique : c'est la page de connexion (accounts.views.connexion).
PREFIXES_PUBLICS = (
    "/connexion/",
    "/annuler/",
    "/pointage/",
    "/vos-donnees/",
    "/accessibilite/",
    "/.well-known/security.txt",
    "/static/",
    "/sante",
    "/manifest.webmanifest",
    "/sw.js",
)

# Pages dont l'adresse contient un jeton personnel (lien reçu par e-mail).
PREFIXES_A_JETON = ("/annuler/", "/pointage/")

SESSION_MFA = "mfa_verifie"
SESSION_CONNEXION_LE = "connexion_le"
SESSION_ACTIVITE = "derniere_activite"
SESSION_EXPIREE = "session_expiree"
# Connexion sans double authentification (profil qui la rend facultative, droits limités au pointage).
SESSION_SANS_CODE = "connexion_sans_code"
SESSION_CODE_DEMANDE = "code_desormais_demande"
ECRITURE_ACTIVITE_SECONDES = 60


class ClientIpMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.client_ip = client_ip(request)
        request.droits = SimpleLazyObject(lambda: Droits(request.user))
        return self.get_response(request)


def est_publique(path):
    return path == "/" or path.startswith(PREFIXES_PUBLICS)


def est_connecte(request):
    """Agent actif, passé par la double authentification (ou dispensé), dans une session ouverte avec le numéro de
    version actuel de son compte (core/services/sessions.py : « Fermer toutes les sessions », désactivation…)."""
    user = request.user
    return bool(user.is_authenticated and user.is_active and request.session.get(SESSION_MFA) is True
                and sessions.session_a_jour(request, user))


def requete_automatique(request):
    """Requête qui ne traduit pas une action de l'agent (ne prolonge pas la session)."""
    return request.method == "HEAD" or bool(request.headers.get("X-Seniors-Automatique"))


def secondes_restantes(request):
    """Secondes avant la fermeture de la session d'un agent connecté : la plus proche de la fin après inactivité et
    de la durée maximale (SESSION_COOKIE_AGE après la connexion). Ne change rien à la session : sert à prévenir
    l'agent avant la fermeture (core/static/core/fin-de-session.js, ACC-08)."""
    session = request.session
    maintenant = int(timeutils.now().timestamp())
    connexion = session.get(SESSION_CONNEXION_LE, maintenant)
    derniere = session.get(SESSION_ACTIVITE, maintenant)
    limite = Parametres.charger().inactivite_minutes * 60
    return max(0, min(derniere + limite, connexion + settings.SESSION_COOKIE_AGE) - maintenant)


class IdleTimeoutMiddleware:
    """Déconnexion après une période sans activité (paramètre, 60 minutes par défaut) et au plus tard
    SESSION_COOKIE_AGE après la connexion."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if est_connecte(request):
            session = request.session
            maintenant = int(timeutils.now().timestamp())
            connexion = session.get(SESSION_CONNEXION_LE, maintenant)
            derniere = session.get(SESSION_ACTIVITE, maintenant)
            limite = Parametres.charger().inactivite_minutes * 60
            if maintenant - derniere > limite or maintenant - connexion > settings.SESSION_COOKIE_AGE:
                # Aperçu « Voir comme » en cours : sa fin est notée au journal.
                voir_comme.terminer(request, "deconnexion")
                sessions.retirer(request)
                logout(request)
                request.session[SESSION_EXPIREE] = True
                if est_publique(request.path_info):
                    # Page publique (lien d'annulation d'un participant ouvert sur un navigateur où un agent était
                    # connecté) : elle s'affiche, sans détour par la connexion (le jeton resterait dans l'adresse).
                    return self.get_response(request)
                if request.headers.get("Accept", "").startswith("application/json"):
                    return JsonResponse({"erreur": "session_expiree"}, status=401)
                return redirect(f"{settings_login_url()}?suite={quote(request.path, safe='/')}")
            if maintenant - derniere >= ECRITURE_ACTIVITE_SECONDES and not requete_automatique(request):
                session[SESSION_ACTIVITE] = maintenant
                sessions.noter_activite(request)
        return self.get_response(request)


def settings_login_url():
    return reverse(settings.LOGIN_URL)


class LoginRequiredMiddleware:
    """Toute page hors PREFIXES_PUBLICS exige un agent actif ayant passé la double authentification."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if est_publique(path):
            return self.get_response(request)
        if not est_connecte(request):
            if request.user.is_authenticated:
                voir_comme.terminer(request, "deconnexion")
                sessions.retirer(request)
                logout(request)
            if request.headers.get("Accept", "").startswith("application/json"):
                return JsonResponse({"erreur": "non_connecte"}, status=401)
            if request.method != "GET":
                return redirect(settings_login_url())
            return redirect(f"{settings_login_url()}?suite={quote(path, safe='/')}")
        if request.session.get(SESSION_SANS_CODE) and double_authentification_exigee(request.user):
            # Droits élargis (ou profil changé) depuis une connexion sans code : nouvelle connexion, avec le code.
            voir_comme.terminer(request, "deconnexion")
            sessions.retirer(request)
            logout(request)
            request.session[SESSION_CODE_DEMANDE] = True
            if request.headers.get("Accept", "").startswith("application/json"):
                return JsonResponse({"erreur": "non_connecte"}, status=401)
            return redirect(settings_login_url())
        response = self.get_response(request)
        response["Cache-Control"] = "no-store"
        return response


class SecurityHeadersMiddleware:
    """Politique de sécurité du contenu : aucun script ni style en ligne, rien venant d'un autre site."""

    POLICY = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
        "connect-src 'self'; worker-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; "
        "object-src 'none'; frame-ancestors 'none'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info.startswith(PREFIXES_A_JETON):
            # Toute réponse des pages ouvertes par un lien personnel (annulation, pointage), pages d'erreur
            # comprises : le jeton de l'adresse ne part jamais en référent et la page n'est pas gardée en cache.
            response["Referrer-Policy"] = "strict-origin"
            response["Cache-Control"] = "no-store"
        response.setdefault("Content-Security-Policy", self.POLICY)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        response.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response
