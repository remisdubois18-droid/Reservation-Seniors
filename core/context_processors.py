"""Variables communes à tous les gabarits."""

from django.conf import settings

from core.models import Parametres


def site(request):
    contexte = {
        "nom_application": "Activités Seniors",
        "version": settings.SENIORS_VERSION,
        "env": settings.SENIORS_ENV,
        "auteur": settings.SENIORS_AUTHOR_NAME,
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
            }
        )
    return contexte
