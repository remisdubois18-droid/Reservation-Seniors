"""Variables communes à tous les gabarits."""

from django.conf import settings
from django.utils.functional import SimpleLazyObject

from core.middleware import est_connecte, secondes_restantes
from core.models import Parametres


def _parametres_ou_rien():
    """Paramètres pour le pied de page (coordonnées du service, état d'accessibilité), lus seulement si la page les
    affiche ; None si la base ne répond pas (page d'erreur 500), le pied s'affiche alors sans eux."""
    try:
        return Parametres.charger()
    except Exception:  # noqa: BLE001 — une page d'erreur ne doit jamais provoquer une seconde erreur
        return None


def site(request):
    contexte = {
        "nom_application": "Activités Seniors",
        "version": settings.SENIORS_VERSION,
        "env": settings.SENIORS_ENV,
        "licencie": settings.SENIORS_LICENSEE_NAME,
        "reglages": SimpleLazyObject(_parametres_ou_rien),
    }
    droits = getattr(request, "droits", None)
    if droits is not None and getattr(request.user, "is_authenticated", False):
        parametres = Parametres.charger()
        contexte.update(
            {
                "menu": droits.menu(),
                "parametres": parametres,
                "donnees_demo": parametres.donnees_demo,
                "section": getattr(request, "section", ""),
                # Aperçu « Voir comme » en cours (core/voir_comme.py) : bandeau en haut de chaque page.
                "voir_comme": getattr(request, "voir_comme", None),
                # Fin de session vue de la page (core/static/core/fin-de-session.js, DRO-12).
                "session_limite": parametres.inactivite_minutes * 60,
                # Avertissement avant la fermeture de la session par le serveur (ACC-08).
                "session_restant": secondes_restantes(request) if est_connecte(request) else None,
            }
        )
    return contexte
