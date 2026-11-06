from django.urls import path

from participants import annulation

app_name = "annulation"

urlpatterns = [
    path("<str:jeton>/", annulation.page, name="page"),
]
