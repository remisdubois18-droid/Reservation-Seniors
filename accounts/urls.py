from django.urls import path

from accounts import views

app_name = "accounts"

urlpatterns = [
    path("connexion/", views.connexion, name="login"),
    path("connexion/code/", views.code, name="code"),
    path("connexion/activation/", views.activation, name="activation"),
    # Lien d'activation : sous le préfixe des liens personnels (hors des journaux nginx, masqué dans ceux de
    # l'application : core/logs.py, deploy/nginx/).
    path("connexion/mot-de-passe/activer/<str:uid>/<str:jeton>/", views.activer, name="activer"),
    path("connexion/deconnexion/", views.deconnexion, name="logout"),
    path("connexion/mot-de-passe-oublie/", views.mot_de_passe_oublie, name="mot_de_passe_oublie"),
    path("connexion/mot-de-passe/<str:uid>/<str:jeton>/", views.choisir_mot_de_passe, name="choisir_mot_de_passe"),
    path("connexion/microsoft/", views.oidc_depart, name="oidc_depart"),
    path("connexion/microsoft/retour/", views.oidc_retour, name="oidc_retour"),
    path("mon-compte/", views.mon_compte, name="mon_compte"),
    path("mon-compte/mot-de-passe/", views.changer_mot_de_passe, name="changer_mot_de_passe"),
    path("mon-compte/codes-de-secours/", views.nouveaux_codes, name="nouveaux_codes"),
]
