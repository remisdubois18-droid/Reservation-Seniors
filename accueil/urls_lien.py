from django.urls import path

from accueil import lien

app_name = "lien_pointage"

urlpatterns = [
    path("<str:jeton>/", lien.accueil, name="accueil"),
    path("<str:jeton>/<str:uuid>/", lien.seance, name="seance"),
]
