from django.urls import path

from activites import views

app_name = "activites"

urlpatterns = [
    path("", views.semaine, name="semaine"),
    path("seance/<uuid:uuid>/", views.seance, name="seance"),
    path("seance/<uuid:uuid>/modifier/", views.modifier_seance, name="modifier_seance"),
    path("seance/<uuid:uuid>/annuler/", views.annuler_seance, name="annuler_seance"),
    path("seance/<uuid:uuid>/inscrire/", views.inscrire_recherche, name="inscrire"),
    path("seance/<uuid:uuid>/inscrire/<uuid:participant_uuid>/", views.inscrire_personne, name="inscrire_personne"),
    path("nouvelle-seance/", views.choisir_activite, name="choisir_activite"),
    path("nouvelle-seance/<uuid:uuid>/", views.nouvelle_seance, name="nouvelle_seance"),
    path("seances-repetees/<uuid:uuid>/", views.seances_repetees, name="seances_repetees"),
    path("inscription/<uuid:uuid>/retirer/", views.retirer, name="retirer"),
    path("inscription/<uuid:uuid>/justification/", views.justification, name="justification"),
    path("inscription/<uuid:uuid>/confirmer/", views.confirmer, name="confirmer"),
]
