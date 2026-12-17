"""Variables communes à tous les gabarits."""

from django.conf import settings

from core.models import Parametres


def site(request):
    contexte = {
        "nom_application": "Activités Seniors",
        "version": settings.SENIORS_VERSION,
        "env": settings.SENIORS_ENV,
        "licencie": settings.SENIORS_LICENSEE_NAME,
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
            }
        )
    return contexte
