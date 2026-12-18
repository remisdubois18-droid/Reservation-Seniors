from django.urls import path

from participants import annulation, donnees

app_name = "annulation"

urlpatterns = [
    path("<str:jeton>/", annulation.page, name="page"),
    path("<str:jeton>/mes-donnees/", donnees.page, name="donnees"),
]
