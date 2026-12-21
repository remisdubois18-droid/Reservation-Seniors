"""Recherche et pages des listes de personnes (MET-04, DES-05) : le serveur ne renvoie qu'une page de 50 fiches ou
les 50 premiers résultats d'une recherche faite à partir de 2 lettres. Le texte cherché n'est jamais dans l'adresse
(le journal du serveur web garde les adresses) : il part dans l'en-tête X-Recherche ou dans un formulaire POST."""

import unicodedata
from urllib.parse import unquote

from django.core.paginator import Paginator

PAR_PAGE = 50
RESULTATS_MAX = 50
LONGUEUR_MIN = 2


def normaliser(texte):
    """Sans accents ni majuscules, espaces simples : « Hélène  Dupré » → « helene dupre »."""
    decompose = unicodedata.normalize("NFD", texte or "")
    return " ".join("".join(c for c in decompose if not unicodedata.combining(c)).lower().split())


def texte_cherche(request):
    """Texte cherché : en-tête X-Recherche (encodé comme une adresse) ou champ « q » d'un formulaire POST."""
    if request.method == "POST":
        texte = request.POST.get("q", "")
    else:
        texte = unquote(request.headers.get("X-Recherche", ""))
    return " ".join(texte.split())[:100]


def chercher(qs, texte):
    """Identifiants des fiches de `qs` dont « nom prénom » ou « prénom nom » contient le texte (sans tenir compte des
    accents), dans l'ordre de `qs`. Seuls les noms sont lus, et ils restent sur le serveur."""
    cle = normaliser(texte)
    return [pk for pk, nom, prenom in qs.values_list("pk", "nom", "prenom")
            if cle in normaliser(f"{nom} {prenom} {prenom} {nom}")]


def montrer(request, qs):
    """Fiches de `qs` (déjà limité aux droits de l'agent et trié) à montrer : résultats d'une recherche (50 au plus) ou
    une page de la liste. Retourne le contexte {personnes, q, nb_resultats, trop, page}."""
    texte = texte_cherche(request)
    if len(texte) >= LONGUEUR_MIN:
        ids = chercher(qs, texte)
        personnes = list(qs.filter(pk__in=ids[:RESULTATS_MAX]))
        return {"personnes": personnes, "q": texte, "nb_resultats": len(ids), "trop": len(ids) > RESULTATS_MAX,
                "page": None, "longueur_min": LONGUEUR_MIN}
    page = Paginator(qs, PAR_PAGE).get_page(request.GET.get("page"))
    return {"personnes": list(page.object_list), "q": texte, "page": page, "longueur_min": LONGUEUR_MIN}
