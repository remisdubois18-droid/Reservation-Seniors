"""Profils préréglés conformes aux repères validés en réunion (prototype, « Quatre profils proposés »).

- Gestionnaire : « organise les activités au quotidien » — créer activités et séances, gérer inscriptions et listes
  d'attente, voir les fiches et les coordonnées, statistiques et exports ; pas de comptes ni de droits. Paramètres,
  journal et données personnelles ne lui sont pas attribués (non cités).
- Intervenant extérieur : description alignée sur la règle appliquée (séances qu'il anime).
Seuls les profils changent : les comptes existants gardent leurs droits.
"""

from django.db import migrations

GESTIONNAIRE = (
    "Organise les activités au quotidien : séances, inscriptions et listes d’attente, fiches et coordonnées, "
    "activités et formules, statistiques et export. Ni comptes et droits, ni paramètres, ni journal."
)
INTERVENANT = "Voit uniquement les séances qu’il anime et peut seulement pointer."


def appliquer(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    ModeleDroits.objects.filter(code="gestionnaire").update(
        description=GESTIONNAIRE, acces_coordonnees="toutes", referentiels=True
    )
    ModeleDroits.objects.filter(code="intervenant").update(description=INTERVENANT)


class Migration(migrations.Migration):
    dependencies = [("core", "0006_libelle_raison")]
    operations = [migrations.RunPython(appliquer, migrations.RunPython.noop)]
