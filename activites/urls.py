from django.urls import path

from activites import views

app_name = "activites"

urlpatterns = [
    path("", views.semaine, name="semaine"),
]
