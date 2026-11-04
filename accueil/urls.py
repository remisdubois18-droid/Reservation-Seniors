from django.urls import path

from accueil import views

app_name = "accueil"

urlpatterns = [
    path("", views.jour, name="jour"),
]
