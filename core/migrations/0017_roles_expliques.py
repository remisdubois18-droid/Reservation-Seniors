"""Rôles expliqués simplement (« pour qui »), si leur description n'a pas été changée dans l'administration."""

from django.db import migrations

NOUVELLES = {
    "administrateur": "Pour la ou les personnes responsables de l’application : tout, y compris ajouter des collègues "
    "et régler leurs droits.",
    "agent": "Pour les agents du Service Seniors. Au départ, mêmes droits que l’administrateur (choix du service : tout "
    "le monde voit tout).",
    "gestionnaire": "Pour la personne qui organise les activités au quotidien : séances, inscriptions, fiches, "
    "statistiques. Ne touche pas aux comptes ni aux réglages.",
    "animateur": "Pour la personne qui anime une activité : voit qui est inscrit et fait le pointage. Ne voit pas les "
    "fiches ni les coordonnées.",
}
ANCIENNES = {
    "gestionnaire": "Organise les activités au quotidien : séances, inscriptions et listes d’attente, fiches et "
    "coordonnées, activités et formules, statistiques et export. Ni comptes et droits, ni paramètres, ni journal.",
    "administrateur": "Tout, y compris les comptes, les droits, les paramètres et le journal.",
    "agent": "Réglage de départ de tout le service : tout faire comme l’administrateur. L’administration peut retirer "
    "ici la gestion des comptes et des droits.",
    "animateur": "Pointage et lecture des inscrits, sans coordonnées ni statistiques.",
}


def expliquer(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    for code, texte in NOUVELLES.items():
        ModeleDroits.objects.filter(code=code, description=ANCIENNES[code]).update(description=texte)


def revenir(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    for code, texte in ANCIENNES.items():
        ModeleDroits.objects.filter(code=code, description=NOUVELLES[code]).update(description=texte)


class Migration(migrations.Migration):
    dependencies = [("core", "0016_libelle_droit_comptes")]
    operations = [migrations.RunPython(expliquer, revenir)]
