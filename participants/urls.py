from django.urls import path

from participants import views

app_name = "participants"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("nouvelle-fiche/", views.creer, name="creer"),
    path("fiche/<uuid:uuid>/", views.fiche, name="fiche"),
    path("fiche/<uuid:uuid>/modifier/", views.modifier, name="modifier"),
    path("fiche/<uuid:uuid>/renouveler/", views.renouveler, name="renouveler"),
    path("fiche/<uuid:uuid>/reactiver/", views.reactiver, name="reactiver"),
    path("absences-repetees/", views.absences_repetees, name="absences"),
    path("absences-repetees/<uuid:uuid>/", views.absence_detail, name="absence_detail"),
    path("renouvellement/", views.preparer_renouvellement, name="renouvellement"),
    path("a-contacter/", views.a_contacter, name="a_contacter"),
    path("a-contacter/<uuid:uuid>/prevenu/", views.marquer_prevenu, name="marquer_prevenu"),
]
