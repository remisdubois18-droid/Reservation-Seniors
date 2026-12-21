from django.urls import include, path
from django.views.decorators.http import require_safe

from accounts import views as accounts_views
from core import views as core_views

urlpatterns = [
    # La page d'accueil du site est la connexion : rien n'est accessible sans compte, et aucun compte ne se crée
    # depuis le site (seul un administrateur en crée ; le premier par la commande createadmin à l'installation).
    # Affichage seulement : le formulaire envoie vers /connexion/ (essais limités aussi par nginx).
    path("", require_safe(accounts_views.connexion), name="racine"),
    # Pages publiques hors connexion, ouvertes par un lien personnel reçu par e-mail : le participant annule sa venue.
    path("annuler/", include("participants.urls_annulation")),
    # Lien de pointage d'un intervenant extérieur (sans compte) : séances du jour de ses activités seulement.
    path("pointage/", include("accueil.urls_lien")),
    # Mention d'information des participants (RGPD), lisible sans compte.
    path("vos-donnees/", require_safe(core_views.confidentialite), name="confidentialite"),
    # Déclaration d'accessibilité (loi n° 2005-102, article 47), lisible sans compte.
    path("accessibilite/", require_safe(core_views.accessibilite), name="accessibilite"),
    # Contact pour signaler une faille de sécurité (RFC 9116), réglé dans « Régler les paramètres ».
    path(".well-known/security.txt", require_safe(core_views.security_txt), name="security_txt"),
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
