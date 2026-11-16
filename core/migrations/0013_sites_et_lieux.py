"""Sites (ensembles avec adresse) et lieux rattachés à un ou plusieurs sites."""

import django.db.models.deletion
from django.db import migrations, models


def rattacher_lieux(apps, schema_editor):
    """Chaque lieu existant est rattaché aux sites des activités qui l'utilisent (lieu par défaut ou séances) ;
    un lieu encore inutilisé est rattaché à tous les sites, pour que rien ne disparaisse des choix."""
    Lieu = apps.get_model("core", "Lieu")
    Ensemble = apps.get_model("core", "Ensemble")
    Activite = apps.get_model("core", "Activite")
    Seance = apps.get_model("core", "Seance")
    tous = list(Ensemble.objects.all())
    for lieu in Lieu.objects.all():
        sites = set(Activite.objects.filter(lieu_defaut=lieu).values_list("ensemble_id", flat=True))
        sites |= set(Seance.objects.filter(lieu=lieu).values_list("activite__ensemble_id", flat=True))
        lieu.sites.set(sites or [e.pk for e in tous])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_rappel_48_heures"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="ensemble",
            options={"ordering": ["ordre", "nom"], "verbose_name": "site"},
        ),
        migrations.AddField(
            model_name="ensemble",
            name="adresse",
            field=models.CharField(
                blank=True,
                help_text="Facultative. Indiquée aux participants dans les e-mails, avec le lieu de la séance.",
                max_length=250,
                verbose_name="adresse",
            ),
        ),
        migrations.AddField(
            model_name="lieu",
            name="sites",
            field=models.ManyToManyField(
                related_name="lieux", to="core.ensemble", verbose_name="sites"
            ),
        ),
        migrations.AlterField(
            model_name="activite",
            name="ensemble",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="activites",
                to="core.ensemble",
                verbose_name="site",
            ),
        ),
        migrations.AlterField(
            model_name="agent",
            name="referentiels",
            field=models.BooleanField(
                default=True,
                verbose_name="activités, formules, sites, lieux et intervenants",
            ),
        ),
        migrations.AlterField(
            model_name="ensemble",
            name="nom",
            field=models.CharField(
                max_length=80, unique=True, verbose_name="nom du site"
            ),
        ),
        migrations.AlterField(
            model_name="ensemble",
            name="ordre",
            field=models.PositiveSmallIntegerField(
                default=0, verbose_name="ordre d’affichage"
            ),
        ),
        migrations.AlterField(
            model_name="modeledroits",
            name="referentiels",
            field=models.BooleanField(
                default=True,
                verbose_name="activités, formules, sites, lieux et intervenants",
            ),
        ),
        migrations.RunPython(rattacher_lieux, migrations.RunPython.noop),
    ]
