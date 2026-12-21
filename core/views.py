"""Pages transverses : erreurs, santé du service, refus CSRF, page publique « Vos données personnelles »,
/.well-known/security.txt."""

import datetime as dt
import hashlib
import hmac
import json
import re
import unicodedata

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import connection
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_safe

from core import aide as aide_pages
from core import liens, timeutils, voir_comme
from core.middleware import secondes_restantes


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


def _site_autorise(site, domaines):
    trouvees = liens.adresses(site)
    return len(trouvees) == 1 and trouvees[0][1] is not None and liens.hote_autorise(trouvees[0][1], domaines)


def avec_liens(texte, domaines=None):
    """Texte échappé, avec les adresses e-mail et les sites cliquables. Seuls les sites des domaines autorisés
    deviennent des liens (audit du 21 décembre 2026, DRO-03) : une autre adresse reste du simple texte."""
    if domaines is None:
        domaines = liens.domaines_autorises()
    morceaux, position = [], 0
    for trouve in _LIEN.finditer(texte):
        morceaux.append(escape(texte[position:trouve.start()]))
        if trouve["email"]:
            morceaux.append(format_html('<a href="mailto:{}">{}</a>', trouve["email"], trouve["email"]))
        elif _site_autorise(trouve["site"], domaines):
            site = trouve["site"]
            adresse = site if site.lower().startswith("http") else f"https://{site}"
            morceaux.append(format_html('<a href="{}" rel="noopener">{}</a>', adresse, site))
        else:
            morceaux.append(escape(trouve["site"]))
        position = trouve.end()
    morceaux.append(escape(texte[position:]))
    return mark_safe("".join(morceaux))  # noqa: S308 — chaque morceau est échappé ci-dessus


def blocs_mention(texte):
    """Texte de la mention d'information → titres (lignes finissant par « ? ») et paragraphes."""
    domaines = liens.domaines_autorises()
    return [
        {"titre": ligne.endswith("?"), "texte": ligne, "html": avec_liens(ligne, domaines)}
        for ligne in (brute.strip() for brute in texte.splitlines())
        if ligne
    ]


# Partie « Combien de temps ? » (ou « Durée de conservation ? ») du texte d'information, et morceau de phrase sur la
# conservation des inscriptions des participants.
TITRE_DUREE = re.compile(r"combien de temps|dur[ée]e|conserv", re.IGNORECASE)
OBJET_DUREE = re.compile(r"inscri|particip", re.IGNORECASE)
NOMBRE_DE_MOIS = re.compile(r"\b\d{1,3}(?=\s+mois\b)")
MORCEAUX = re.compile(r"[^.;,:]+[.;,:]?")


def phrase_duree(mois):
    return f"Les données d’inscription aux activités sont conservées {mois} mois après la date."


def avec_duree(texte, mois):
    """La durée de conservation des participants écrite dans le texte suit celle qui est réglée (RGP-07).

    Seule la partie « Combien de temps ? » est touchée, et dans cette partie seulement le premier morceau de phrase
    qui parle des inscriptions ou des participants avec un nombre de mois : « conservées 24 mois » devient
    « conservées 36 mois ».
    Si cette partie existe sans une telle phrase, la phrase de la durée réglée y est ajoutée. Renvoie (texte, partie
    trouvée) : sans partie « Combien de temps ? », la page l'ajoute elle-même."""
    lignes, dans_la_partie, partie_trouvee, phrase_trouvee = [], False, False, False
    for ligne in texte.splitlines():
        propre = ligne.strip()
        if propre.endswith("?"):
            if dans_la_partie and not phrase_trouvee:
                lignes.append(phrase_duree(mois))
            dans_la_partie = bool(TITRE_DUREE.search(propre))
            partie_trouvee = partie_trouvee or dans_la_partie
        elif dans_la_partie and not phrase_trouvee:
            # Seul le morceau de phrase (entre deux signes de ponctuation) qui parle des inscriptions ou des
            # participants et donne un nombre de mois change : « 1 mois pour les images, 24 mois pour les
            # inscriptions » ne touche que le second.
            morceaux = MORCEAUX.findall(ligne)
            for rang, morceau in enumerate(morceaux):
                if OBJET_DUREE.search(morceau) and NOMBRE_DE_MOIS.search(morceau):
                    morceaux[rang] = NOMBRE_DE_MOIS.sub(str(mois), morceau, count=1)
                    ligne, phrase_trouvee = "".join(morceaux), True
                    break
        lignes.append(ligne)
    if dans_la_partie and not phrase_trouvee:
        lignes.append(phrase_duree(mois))
    return "\n".join(lignes), partie_trouvee


@require_safe
def maintien_session(request):
    """Temps restant avant la fermeture de la session (ACC-08). Une requête marquée automatique
    (en-tête X-Seniors-Automatique) le lit sans rien prolonger ; une requête sans cette marque (bouton « Rester
    connecté ») compte comme une activité de l'agent, comme toute page ouverte (core/middleware.py). Les règles
    d'inactivité et de durée maximale ne changent pas."""
    return JsonResponse({"restant": secondes_restantes(request)}, headers={"Cache-Control": "no-store"})


def confidentialite(request):
    """Mention d'information des participants (RGPD), sans compte : lien en bas des e-mails et de la page
    d'annulation ; à imprimer pour la remettre à l'adhésion. Texte réglé par le délégué à la protection des données
    (administration/views.py, texte_information) ; la durée de conservation affichée est toujours celle qui est
    réglée."""
    from core.models import Parametres

    parametres = Parametres.charger()
    texte, partie_trouvee = avec_duree(parametres.mention_information, parametres.conservation_participants_mois)
    return render(request, "core/confidentialite.html", {
        "service": parametres.nom_service, "blocs": blocs_mention(texte),
        "phrase_duree": None if partie_trouvee else phrase_duree(parametres.conservation_participants_mois),
        "page_publique": True,
    })


def accessibilite(request):
    """Déclaration d'accessibilité, sans compte : lien en pied de chaque page. État, date, résultats de l'audit,
    contact et schéma pluriannuel réglés dans les paramètres ; sans audit, l'état est « non conforme »."""
    from core.models import Parametres

    parametres = Parametres.charger()
    return render(request, "core/accessibilite.html", {"service": parametres.nom_service, "page_publique": True})


def aide(request):
    """Aide en ligne : un choix de guides, un par profil. Réservée aux agents connectés (l'intergiciel renvoie les
    autres vers la connexion) ; aucun droit particulier n'est nécessaire : les guides ne contiennent aucune donnée."""
    request.section = "aide"
    return render(request, "core/aide.html", {"pages": aide_pages.PAGES, "page": None})


def aide_page(request, slug):
    """Un guide, assemblé à partir des fichiers Markdown du dépôt (core/aide.py)."""
    page = aide_pages.PAR_SLUG.get(slug)
    if page is None:
        raise Http404
    request.section = "aide"
    try:
        contenu, sommaire = aide_pages.rendre(aide_pages.markdown_de_la_page(page))
    except (OSError, aide_pages.SectionIntrouvable):
        raise Http404 from None
    return render(request, "core/aide.html", {"pages": aide_pages.PAGES, "page": page, "contenu": contenu,
                                              "sommaire": sommaire})


def _une_ligne(texte):
    """Texte sur une seule ligne : tout caractère de contrôle ou séparateur de ligne (y compris U+0085, U+2028,
    U+2029) devient une espace. Aucun réglage ne peut ainsi ajouter un champ au fichier security.txt."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in texte).strip()


def contenu_security_txt(parametres):
    """Texte de /.well-known/security.txt (RFC 9116), ou None tant que le contact de sécurité ou la date de fin de
    validité ne sont pas renseignés dans « Régler les paramètres » (rien n'est inventé)."""
    if not parametres.securite_contact or not parametres.securite_expiration:
        return None
    # Fin de validité : le dernier jour réglé à 23 h 59 min 59 s, heure de Paris, écrite en temps universel.
    fin = timeutils.aware(dt.datetime.combine(parametres.securite_expiration, dt.time(23, 59, 59)))
    lignes = [
        f"# Signaler une faille de sécurité de l’application {_une_ligne(parametres.nom_service)}.",
        f"Contact: mailto:{_une_ligne(parametres.securite_contact)}",
        f"Expires: {fin.astimezone(dt.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "Preferred-Languages: fr",
        f"Canonical: {settings.SENIORS_SITE_URL}/.well-known/security.txt",
    ]
    if parametres.securite_delai_reponse:
        lignes.insert(1, f"# Délai de première réponse : {_une_ligne(parametres.securite_delai_reponse)}")
    return "\n".join(lignes) + "\n"


def security_txt(request):
    """Contact pour signaler une faille de sécurité (RFC 9116), sans compte. 404 tant qu'il n'est pas renseigné."""
    from core.models import Parametres

    contenu = contenu_security_txt(Parametres.charger())
    if contenu is None:
        raise Http404
    return HttpResponse(contenu, content_type="text/plain; charset=utf-8")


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
    "core/fin-de-session.js",
    "core/icone.svg",
    "core/icone-192.png",
    "accueil/pointage.js",
    "accueil/hors-connexion.js",
)


def service_worker(request):
    """Service worker servi à la racine (portée « / ») : voir core/static/core/sw.js.

    La liste des fichiers à garder pour le mode hors connexion est calculée ici, avec les noms définitifs des
    fichiers statiques (empreintes en production). Le cache porte une empreinte (version et fichiers, avec une clé du
    serveur), jamais le numéro de version : /sw.js se lit sans compte (audit du 21 décembre 2026, PUB-07).
    """
    with open(finders.find("core/sw.js"), encoding="utf-8") as fichier:
        contenu = fichier.read()
    fichiers = [static(f) for f in FICHIERS_HORS_CONNEXION]
    page = reverse("accueil:hors_connexion")
    empreinte = hmac.new(settings.SECRET_KEY.encode("utf-8"),
                         json.dumps(["sw", settings.SENIORS_VERSION, fichiers, page]).encode("utf-8"),
                         hashlib.sha256).hexdigest()[:16]
    config = {"cache": empreinte, "fichiers": fichiers, "page": page}
    contenu = contenu.replace("/*__CONFIG__*/{}", json.dumps(config))
    response = HttpResponse(contenu, content_type="application/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response
