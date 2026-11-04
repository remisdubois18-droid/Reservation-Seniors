from django.urls import path

from participants import views

app_name = "participants"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("nouvelle-fiche/", views.creer, name="creer"),
    path("fiche/<uuid:uuid>/", views.fiche, name="fiche"),
]
