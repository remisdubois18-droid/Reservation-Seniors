from django.urls import include, path
from django.views.decorators.http import require_safe

from accounts import views as accounts_views
from core import views as core_views

urlpatterns = [
    # La page d'accueil du site est la connexion : rien n'est accessible sans compte, et aucun compte ne se crée
    # depuis le site (seul un administrateur en crée ; le premier par la commande createadmin à l'installation).
    # Affichage seulement : le formulaire envoie vers /connexion/ (essais limités aussi par nginx).
    path("", require_safe(accounts_views.connexion), name="racine"),
    # Seule page publique hors connexion : la personne annule sa venue avec le lien personnel de ses e-mails.
    path("annuler/", include("participants.urls_annulation")),
    path("", include("accounts.urls")),
    path("", include("core.urls")),
    path("accueil/", include("accueil.urls")),
    path("activites/", include("activites.urls")),
    path("participants/", include("participants.urls")),
    path("statistiques/", include("statistiques.urls")),
    path("administration/", include("administration.urls")),
    path("sante", core_views.sante, name="sante"),
]

handler403 = "core.views.erreur_403"
handler404 = "core.views.erreur_404"
handler500 = "core.views.erreur_500"
