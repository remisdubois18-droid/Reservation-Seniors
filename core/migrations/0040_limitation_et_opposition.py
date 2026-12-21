"""Audit du 21 décembre 2026 (RGP-13) : état « utilisation limitée » de la fiche, et demandes de limitation et
d'opposition envoyées par le lien personnel. Rien n'est modifié dans les données existantes."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0039_securite_connexions"),
    ]

    operations = [
        migrations.AddField(
            model_name="participant",
            name="limitee_le",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="utilisation limitée le"
            ),
        ),
        migrations.AlterField(
            model_name="demandedonnees",
            name="type",
            field=models.CharField(
                choices=[
                    ("copie", "Copie de ses données"),
                    ("correction", "Correction d’une information"),
                    ("effacement", "Effacement de ses données"),
                    ("limitation", "Limitation de l’utilisation de ses données"),
                    ("opposition", "Opposition à l’utilisation de ses données"),
                ],
                max_length=12,
                verbose_name="demande",
            ),
        ),
    ]
