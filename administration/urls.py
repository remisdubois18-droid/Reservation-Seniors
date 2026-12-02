from django.urls import path

from administration import views, views_emails, views_intervenants, views_referentiels

app_name = "administration"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("collegues/", views.comptes_liste, name="comptes"),
    path("collegues/ajouter/", views.ajouter_collegue, name="ajouter_collegue"),
    path("collegues/<uuid:uuid>/", views.compte, name="compte"),
    path("collegues/<uuid:uuid>/droits/", views.compte_droits, name="compte_droits"),
    path("collegues/<uuid:uuid>/identite/", views.compte_identite, name="compte_identite"),
    path("collegues/<uuid:uuid>/<slug:action>/", views.compte_action, name="compte_action"),
    path("profils/", views.modeles, name="modeles"),
    path("profils/creer/", views.modele_creer, name="modele_creer"),
    path("profils/<slug:code>/", views.modele, name="modele"),
    path("profils/<slug:code>/supprimer/", views.modele_supprimer, name="modele_supprimer"),
    path("parametres/", views.parametres, name="parametres"),
    path("e-mails-envoyes/", views_emails.suivi, name="suivi_emails"),
    path("e-mails-envoyes/renvoyer-les-echecs/", views_emails.renvoyer_echecs, name="suivi_emails_renvoyer"),
    path("e-mails-envoyes/<uuid:uuid>/", views_emails.detail, name="suivi_email"),
    path("e-mails-envoyes/<uuid:uuid>/<slug:action>/", views_emails.action, name="suivi_email_action"),
    path("e-mails/", views.emails, name="emails"),
    path("e-mails/lien-d-annulation/", views.email_lien, name="email_lien"),
    path("e-mails/<slug:code>/", views.email, name="email"),
    path("journal/", views.journal_liste, name="journal"),
    path("sites-et-lieux/", views_referentiels.sites, name="sites"),
    path("intervenants/", views_intervenants.liste, name="intervenants"),
    path("intervenants/nouveau/", views_intervenants.intervenant, name="intervenant_creer"),
    path("intervenants/<uuid:uuid>/", views_intervenants.intervenant, name="intervenant"),
    path("activites/", views_referentiels.activites, name="activites"),
    path("activites/nouvelle/", views_referentiels.activite, name="activite_creer"),
    path("activites/<uuid:uuid>/", views_referentiels.activite, name="activite"),
    path("activites/<uuid:uuid>/supprimer/", views_referentiels.activite_supprimer, name="activite_supprimer"),
    path("listes/<slug:code>/", views_referentiels.referentiel_liste, name="referentiel"),
    path("listes/<slug:code>/nouveau/", views_referentiels.referentiel_objet, name="referentiel_creer"),
    path("listes/<slug:code>/<uuid:uuid>/", views_referentiels.referentiel_objet, name="referentiel_objet"),
    path("donnees-personnelles/", views.rgpd_recherche, name="rgpd_recherche"),
    path("donnees-personnelles/<uuid:uuid>/", views.rgpd_fiche, name="rgpd_fiche"),
]
