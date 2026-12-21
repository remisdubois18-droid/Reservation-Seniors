"""Pages transverses : erreurs, santé du service, refus CSRF, page publique « Vos données personnelles »."""

import json
import re

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from core import voir_comme


def sante(request):
    """Supervision : 200 si la base répond (aucune information sensible)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:  # noqa: BLE001 — la supervision ne doit jamais voir de trace
        return HttpResponse("base indisponible", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")


# Adresse e-mail ou site (« www.cnil.fr ») ; la ponctuation qui suit reste du texte. Le filtre urlize de Django
# perd le point de « (www.cnil.fr). ».
_LIEN = re.compile(
    r"(?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)|(?P<site>(?:https?://|www\.)[^\s()<>]*[^\s()<>.,;:!?»])"
)


def avec_liens(texte):
    """Texte échappé, avec les adresses e-mail et les sites cliquables."""
    morceaux, position = [], 0
    for trouve in _LIEN.finditer(texte):
        morceaux.append(escape(texte[position:trouve.start()]))
        if trouve["email"]:
            morceaux.append(format_html('<a href="mailto:{}">{}</a>', trouve["email"], trouve["email"]))
        else:
            site = trouve["site"]
            adresse = site if site.startswith("http") else f"https://{site}"
            morceaux.append(format_html('<a href="{}" rel="noopener">{}</a>', adresse, site))
        position = trouve.end()
    morceaux.append(escape(texte[position:]))
    return mark_safe("".join(morceaux))  # noqa: S308 — chaque morceau est échappé ci-dessus


def blocs_mention(texte):
    """Texte de la mention d'information → titres (lignes finissant par « ? ») et paragraphes."""
    return [
        {"titre": ligne.endswith("?"), "texte": ligne, "html": avec_liens(ligne)}
        for ligne in (brute.strip() for brute in texte.splitlines())
        if ligne
    ]


# « conservées 24 mois » : le nombre de mois qui suit un mot en « conserv… » dans la même phrase.
DUREE_DANS_LA_MENTION = re.compile(r"(\bconserv\w*[^.\d\n]{0,40}?)\b\d{1,3}(\s+mois\b)", re.IGNORECASE)


def avec_duree(texte, mois):
    """La durée de conservation écrite dans le texte suit celle qui est réglée (RGP-07). Renvoie (texte, trouvée)."""
    texte, remplacements = DUREE_DANS_LA_MENTION.subn(lambda m: f"{m.group(1)}{mois}{m.group(2)}", texte)
    return texte, bool(remplacements)


def confidentialite(request):
    """Mention d'information des participants (RGPD), sans compte : lien en bas des e-mails et de la page
    d'annulation ; à imprimer pour la remettre à l'adhésion. Texte réglé par le délégué à la protection des données ;
    la durée de conservation affichée est toujours celle qui est réglée."""
    from core.models import Parametres

    parametres = Parametres.charger()
    texte, duree_dans_le_texte = avec_duree(parametres.mention_information, parametres.conservation_participants_mois)
    return render(request, "core/confidentialite.html", {
        "service": parametres.nom_service, "blocs": blocs_mention(texte),
        "duree": None if duree_dans_le_texte else parametres.conservation_participants_mois,
        "page_publique": True,
    })


def _page_publique(request, status, **cas):
    """Erreur sur la page d'annulation d'un participant : message pour la personne, sans renvoi vers la connexion
    des agents."""
    from core.models import Parametres

    try:
        service = Parametres.charger().nom_service
    except Exception:  # noqa: BLE001 — base indisponible (erreur 500) : la page s'affiche quand même
        service = "Service Seniors"
    gabarit = ("accueil/lien/invalide.html" if request.path.startswith("/pointage/")
               else "participants/annulation/invalide.html")
    return render(request, gabarit, {"service": service, **cas}, status=status)


def csrf_failure(request, reason=""):
    if request.path.startswith(("/annuler/", "/pointage/")):
        return _page_publique(request, 403, expiree=True)
    return render(request, "core/erreur.html", {"titre": "Page expirée", "texte": "La page était ouverte depuis "
                  "trop longtemps. Revenez en arrière, rechargez la page et recommencez."}, status=403)


def erreur_403(request, exception=None):
    if isinstance(exception, voir_comme.LectureSeule):
        return voir_comme.page_lecture_seule(request)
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
    if request.path.startswith(("/annuler/", "/pointage/")):
        return _page_publique(request, 404)
    return render(
        request,
        "core/erreur.html",
        {"titre": "Page introuvable", "texte": "Cette page n’existe pas ou plus.", "icone": "help"},
        status=404,
    )


def erreur_500(request):
    if request.path.startswith(("/annuler/", "/pointage/")):
        return _page_publique(request, 500, probleme=True)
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


FICHIERS_HORS_CONNEXION = (
    "core/seniors.css",
    "core/seniors.js",
    "core/icone.svg",
    "core/icone-192.png",
    "accueil/pointage.js",
    "accueil/hors-connexion.js",
)


def service_worker(request):
    """Service worker servi à la racine (portée « / ») : voir core/static/core/sw.js.

    La liste des fichiers à garder pour le mode hors connexion est calculée ici, avec les noms définitifs des
    fichiers statiques (empreintes en production), et la version du logiciel sert de nom au cache.
    """
    with open(finders.find("core/sw.js"), encoding="utf-8") as fichier:
        contenu = fichier.read()
    config = {
        "version": settings.SENIORS_VERSION,
        "fichiers": [static(f) for f in FICHIERS_HORS_CONNEXION],
        "page": reverse("accueil:hors_connexion"),
    }
    contenu = contenu.replace("/*__CONFIG__*/{}", json.dumps(config))
    response = HttpResponse(contenu, content_type="application/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response
