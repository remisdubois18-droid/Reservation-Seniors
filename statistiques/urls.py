from django.urls import path

from statistiques import views

app_name = "statistiques"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("export.xlsx", views.exporter, name="exporter"),
]
