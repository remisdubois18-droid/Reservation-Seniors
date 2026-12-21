from django.urls import path

from participants import annulation, donnees

app_name = "annulation"

# Les adresses sans jeton d'abord : « mes-donnees » n'est jamais lu comme un jeton.
urlpatterns = [
    path("", annulation.page, name="page"),
    path("mes-donnees/", donnees.page, name="donnees"),
    path("<str:jeton>/", annulation.ouvrir, name="ouvrir"),
    path("<str:jeton>/mes-donnees/", annulation.ouvrir_donnees, name="ouvrir_donnees"),
]
