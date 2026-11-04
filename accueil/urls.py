from django.urls import path

from accueil import views

app_name = "accueil"

urlpatterns = [
    path("", views.jour, name="jour"),
    path("pointage/<uuid:uuid>/", views.pointage, name="pointage"),
    path("pointage/<uuid:uuid>/ajouter/", views.ajouter, name="ajouter"),
    path("hors-connexion/", views.hors_connexion, name="hors_connexion"),
    path("hors-connexion/donnees/", views.donnees_hors_connexion, name="donnees_hors_connexion"),
    path("hors-connexion/jeton/", views.jeton, name="jeton"),
    path("hors-connexion/envoyer/", views.envoyer, name="envoyer"),
    path("ecarts-hors-connexion/", views.ecarts, name="ecarts"),
    path("ecarts-hors-connexion/<uuid:uuid>/", views.ecart, name="ecart"),
]
