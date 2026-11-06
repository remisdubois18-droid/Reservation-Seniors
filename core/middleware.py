"""Intergiciels transverses : adresse IP, en-têtes de sécurité, connexion obligatoire, inactivité."""

from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.functional import SimpleLazyObject

from core import timeutils
from core.models import Parametres
from core.permissions import Droits
from core.security import client_ip

# Pages accessibles sans être connecté (tout le reste exige un agent actif passé par la double authentification).
# La racine « / » est aussi publique : c'est la page de connexion (accounts.views.connexion).
PREFIXES_PUBLICS = (
    "/connexion/",
    "/annuler/",
    "/static/",
    "/sante",
    "/manifest.webmanifest",
    "/sw.js",
)

SESSION_MFA = "mfa_verifie"
SESSION_CONNEXION_LE = "connexion_le"
SESSION_ACTIVITE = "derniere_activite"
SESSION_EXPIREE = "session_expiree"
ECRITURE_ACTIVITE_SECONDES = 60


class ClientIpMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.client_ip = client_ip(request)
        request.droits = SimpleLazyObject(lambda: Droits(request.user))
        return self.get_response(request)


def est_connecte(request):
    user = request.user
    return bool(user.is_authenticated and user.is_active and request.session.get(SESSION_MFA) is True)


def requete_automatique(request):
    """Requête qui ne traduit pas une action de l'agent (ne prolonge pas la session)."""
    return request.method == "HEAD" or bool(request.headers.get("X-Seniors-Automatique"))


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
                logout(request)
                request.session[SESSION_EXPIREE] = True
                if request.headers.get("Accept", "").startswith("application/json"):
                    return JsonResponse({"erreur": "session_expiree"}, status=401)
                return redirect(f"{settings_login_url()}?suite={quote(request.path, safe='/')}")
            if maintenant - derniere >= ECRITURE_ACTIVITE_SECONDES and not requete_automatique(request):
                session[SESSION_ACTIVITE] = maintenant
        return self.get_response(request)


def settings_login_url():
    return reverse(settings.LOGIN_URL)


class LoginRequiredMiddleware:
    """Toute page hors PREFIXES_PUBLICS exige un agent actif ayant passé la double authentification."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if path == "/" or path.startswith(PREFIXES_PUBLICS):
            return self.get_response(request)
        if not est_connecte(request):
            if request.user.is_authenticated:
                logout(request)
            if request.headers.get("Accept", "").startswith("application/json"):
                return JsonResponse({"erreur": "non_connecte"}, status=401)
            if request.method != "GET":
                return redirect(settings_login_url())
            return redirect(f"{settings_login_url()}?suite={quote(path, safe='/')}")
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
        response.setdefault("Content-Security-Policy", self.POLICY)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        response.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response
