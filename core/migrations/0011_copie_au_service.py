"""Copie au service repérée (envoyée à part, sans le lien personnel) ; libellé."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0010_lien_annulation_robuste"),
    ]

    operations = [
        migrations.AddField(
            model_name="emailenfile",
            name="est_copie",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="modeleemail",
            name="copie_service",
            field=models.BooleanField(
                default=True,
                verbose_name="mettre l’adresse générique du service en copie",
            ),
        ),
    ]
