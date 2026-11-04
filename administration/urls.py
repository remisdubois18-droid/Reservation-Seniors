from django.urls import path

from administration import views, views_referentiels

app_name = "administration"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("activites/", views_referentiels.activites, name="activites"),
    path("activites/nouvelle/", views_referentiels.activite, name="activite_creer"),
    path("activites/<uuid:uuid>/", views_referentiels.activite, name="activite"),
    path("listes/<slug:code>/", views_referentiels.referentiel_liste, name="referentiel"),
    path("listes/<slug:code>/nouveau/", views_referentiels.referentiel_objet, name="referentiel_creer"),
    path("listes/<slug:code>/<uuid:uuid>/", views_referentiels.referentiel_objet, name="referentiel_objet"),
    path("donnees-personnelles/<uuid:uuid>/", views.rgpd_fiche, name="rgpd_fiche"),
]
