from django.urls import path

from accueil import views

app_name = "accueil"

urlpatterns = [
    path("", views.jour, name="jour"),
    path("pointage/<uuid:uuid>/", views.pointage, name="pointage"),
    path("pointage/<uuid:uuid>/ajouter/", views.ajouter, name="ajouter"),
    path("ecarts-hors-connexion/", views.ecarts, name="ecarts"),
]
