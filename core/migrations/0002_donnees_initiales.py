"""Valeurs initiales : ensembles, formules, profils préréglés, textes des e-mails, paramètres."""

from django.db import migrations

TOUT = {
    "niveau_general": "modification",
    "acces_coordonnees": "toutes",
    "participants": "modification",
    "peut_pointer": True,
    "seulement_ses_seances": False,
    "statistiques": True,
    "referentiels": True,
    "parametres": True,
    "journal": True,
    "comptes": True,
    "donnees_personnelles": True,
}

PROFILS = [
    ("administrateur", "Administrateur", "Tout, y compris les comptes, les droits, les paramètres et le journal.", TOUT),
    (
        "agent",
        "Agent",
        "Réglage de départ de tout le service : tout faire comme l’administrateur. L’administration peut retirer "
        "ici la gestion des comptes et des droits.",
        TOUT,
    ),
    (
        "gestionnaire",
        "Gestionnaire",
        "Inscriptions, séances, fiches et statistiques, coordonnées de ses secteurs ; pas d’administration. "
        "Contenu exact à confirmer avec le métier.",
        {
            **TOUT,
            "acces_coordonnees": "secteurs",
            "referentiels": False,
            "parametres": False,
            "journal": False,
            "comptes": False,
            "donnees_personnelles": False,
        },
    ),
    (
        "animateur",
        "Animateur",
        "Pointage et lecture des inscrits, sans coordonnées ni statistiques.",
        {
            **TOUT,
            "niveau_general": "lecture",
            "acces_coordonnees": "aucune",
            "participants": "aucun",
            "statistiques": False,
            "referentiels": False,
            "parametres": False,
            "journal": False,
            "comptes": False,
            "donnees_personnelles": False,
        },
    ),
    (
        "intervenant",
        "Intervenant extérieur — pointage seul",
        "Voit uniquement les séances de ses activités et peut seulement pointer.",
        {
            "niveau_general": "aucun",
            "acces_coordonnees": "aucune",
            "participants": "aucun",
            "peut_pointer": True,
            "seulement_ses_seances": True,
            "statistiques": False,
            "referentiels": False,
            "parametres": False,
            "journal": False,
            "comptes": False,
            "donnees_personnelles": False,
        },
    ),
]

EMAILS = [
    (
        "inscrit_depuis_attente",
        "Une place s’est libérée : vous êtes inscrit(e) à {activite}",
        "Bonjour {prenom} {nom},\n\n"
        "Une place s’est libérée. Vous êtes maintenant inscrit(e) à l’activité {activite} :\n"
        "le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "Si vous ne pouvez pas venir, merci de prévenir le {service} au plus vite.\n\n"
        "À bientôt,\n{service}",
    ),
    (
        "seance_modifiee",
        "Changement pour votre activité {activite} du {date}",
        "Bonjour {prenom} {nom},\n\n"
        "La séance de {activite} à laquelle vous êtes inscrit(e) a changé :\n{changements}\n\n"
        "Rendez-vous le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "Pour toute question, contactez le {service}.\n\n{service}",
    ),
    (
        "seance_annulee",
        "Séance annulée : {activite} du {date}",
        "Bonjour {prenom} {nom},\n\n"
        "La séance de {activite} prévue le {date} à {heure} est annulée.\n{motif}\n\n"
        "Nous vous prions de nous en excuser. Pour toute question, contactez le {service}.\n\n{service}",
    ),
]


def creer(apps, schema_editor):
    Ensemble = apps.get_model("core", "Ensemble")
    Formule = apps.get_model("core", "Formule")
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    ModeleEmail = apps.get_model("core", "ModeleEmail")
    Parametres = apps.get_model("core", "Parametres")

    for ordre, nom in enumerate(["Maison des Aînés", "Université du Temps de Vivre"], start=1):
        Ensemble.objects.get_or_create(nom=nom, defaults={"ordre": ordre})
    for ordre, nom in enumerate(["Formule 1", "Formule 2", "UTV"], start=1):
        Formule.objects.get_or_create(nom=nom, defaults={"ordre": ordre})
    for ordre, (code, nom, description, droits) in enumerate(PROFILS, start=1):
        ModeleDroits.objects.update_or_create(
            code=code, defaults={"nom": nom, "description": description, "ordre": ordre, **droits}
        )
    for code, sujet, corps in EMAILS:
        ModeleEmail.objects.get_or_create(code=code, defaults={"sujet": sujet, "corps": corps})
    Parametres.objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
