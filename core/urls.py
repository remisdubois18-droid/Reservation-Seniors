from django.urls import path

from core import views

app_name = "core"

urlpatterns = [
    path("manifest.webmanifest", views.manifeste, name="manifeste"),
    path("sw.js", views.service_worker, name="service_worker"),
]
