"""Pages transverses : erreurs, santé du service, refus CSRF."""

from django.contrib.staticfiles import finders
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static


def sante(request):
    """Supervision : 200 si la base répond (aucune information sensible)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:  # noqa: BLE001 — la supervision ne doit jamais voir de trace
        return HttpResponse("base indisponible", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")


def csrf_failure(request, reason=""):
    return render(request, "core/erreur.html", {"titre": "Page expirée", "texte": "La page était ouverte depuis "
                  "trop longtemps. Revenez en arrière, rechargez la page et recommencez."}, status=403)


def erreur_403(request, exception=None):
    return render(
        request,
        "core/erreur.html",
        {
            "titre": "Cet écran n’est pas accessible avec votre profil",
            "texte": "Si vous en avez besoin, demandez à l’administrateur de l’application de modifier vos droits.",
            "icone": "lock",
        },
        status=403,
    )


def erreur_404(request, exception=None):
    return render(
        request,
        "core/erreur.html",
        {"titre": "Page introuvable", "texte": "Cette page n’existe pas ou plus.", "icone": "help"},
        status=404,
    )


def erreur_500(request):
    return render(
        request,
        "core/erreur.html",
        {"titre": "Un problème est survenu", "texte": "Réessayez dans un instant. Si le problème continue, "
         "prévenez le service informatique.", "icone": "alert"},
        status=500,
    )


def manifeste(request):
    """Manifeste d'application web : rend l'application installable sur la tablette."""
    donnees = {
        "name": "Activités Seniors",
        "short_name": "Seniors",
        "lang": "fr",
        "start_url": "/accueil/",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#f7f5f0",
        "theme_color": "#542d45",
        "icons": [
            {"src": static("core/icone-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("core/icone-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static("core/icone.svg"), "sizes": "any", "type": "image/svg+xml"},
        ],
    }
    response = JsonResponse(donnees, json_dumps_params={"ensure_ascii": False})
    response["Content-Type"] = "application/manifest+json"
    return response


def service_worker(request):
    """Service worker servi à la racine (portée « / »), voir core/static/core/sw.js."""
    chemin = finders.find("core/sw.js")
    with open(chemin, encoding="utf-8") as fichier:
        contenu = fichier.read()
    response = HttpResponse(contenu, content_type="application/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response
