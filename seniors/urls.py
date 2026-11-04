from django.urls import include, path
from django.views.generic import RedirectView

from core import views as core_views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="accueil:jour", permanent=False)),
    path("", include("accounts.urls")),
    path("", include("core.urls")),
    path("accueil/", include("accueil.urls")),
    path("activites/", include("activites.urls")),
    path("participants/", include("participants.urls")),
    path("statistiques/", include("statistiques.urls")),
    path("administration/", include("administration.urls")),
    path("sante", core_views.sante, name="sante"),
]

handler403 = "core.views.erreur_403"
handler404 = "core.views.erreur_404"
handler500 = "core.views.erreur_500"
