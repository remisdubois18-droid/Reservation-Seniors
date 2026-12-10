"""Description du rôle « agent » sans la note de travail entre parenthèses, si elle n'a pas été changée dans
l'administration. Seul ce texte change : l'ancienne version de l'application fonctionne avec."""

from django.db import migrations

ANCIENNE = (
    "Pour les agents du Service Seniors. Au départ, mêmes droits que l’administrateur (choix du service : tout "
    "le monde voit tout)."
)
NOUVELLE = "Pour les agents du Service Seniors. Au départ, mêmes droits que l’administrateur."


def simplifier(apps, schema_editor):
    apps.get_model("core", "ModeleDroits").objects.filter(code="agent", description=ANCIENNE).update(
        description=NOUVELLE
    )


def revenir(apps, schema_editor):
    apps.get_model("core", "ModeleDroits").objects.filter(code="agent", description=NOUVELLE).update(
        description=ANCIENNE
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0021_suivi_emails")]
    operations = [migrations.RunPython(simplifier, revenir)]
