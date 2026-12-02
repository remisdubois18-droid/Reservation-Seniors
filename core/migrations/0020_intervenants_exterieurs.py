"""Les intervenants sont désormais les personnes extérieures, sans compte. Un intervenant « du service » dont le nom
est celui d'un compte actif devient animateur (compte) des activités où il figurait, et n'est plus affiché comme
intervenant ; les autres deviennent des intervenants extérieurs (leur nom reste affiché sur les séances)."""

from django.db import migrations, models


def convertir(apps, schema_editor):
    Intervenant = apps.get_model("core", "Intervenant")
    Agent = apps.get_model("core", "Agent")
    Activite = apps.get_model("core", "Activite")
    Seance = apps.get_model("core", "Seance")
    for intervenant in Intervenant.objects.filter(exterieur=False):
        agent = Agent.objects.filter(is_active=True, nom_complet__iexact=intervenant.nom.strip()).first()
        if agent is None:
            intervenant.exterieur = True
            intervenant.save(update_fields=["exterieur"])
            continue
        activites = set(Activite.objects.filter(intervenant_defaut=intervenant).values_list("id", flat=True))
        activites |= set(Seance.objects.filter(intervenant=intervenant).values_list("activite_id", flat=True))
        for activite in Activite.objects.filter(id__in=activites):
            activite.animateurs.add(agent)
        Activite.objects.filter(intervenant_defaut=intervenant).update(intervenant_defaut=None)
        Seance.objects.filter(intervenant=intervenant).update(intervenant=None)
        intervenant.exterieur = True
        intervenant.actif = False
        intervenant.save(update_fields=["exterieur", "actif"])


class Migration(migrations.Migration):
    dependencies = [("core", "0019_po13_formule_toujours_controlee")]
    operations = [
        migrations.AlterField(
            model_name="intervenant",
            name="exterieur",
            field=models.BooleanField(default=True, verbose_name="intervenant extérieur"),
        ),
        migrations.RunPython(convertir, migrations.RunPython.noop),
    ]
