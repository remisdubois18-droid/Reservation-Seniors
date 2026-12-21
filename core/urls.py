from django.urls import path

from core import views

app_name = "core"

urlpatterns = [
    path("manifest.webmanifest", views.manifeste, name="manifeste"),
    path("aide/", views.aide, name="aide"),
    path("aide/<slug:slug>/", views.aide_page, name="aide_page"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("session/maintien/", views.maintien_session, name="maintien_session"),
]
