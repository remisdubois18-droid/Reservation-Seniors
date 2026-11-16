"""Libellé du droit « comptes » (liens de pointage compris)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0015_sans_pointage_seul"),
    ]

    operations = [
        migrations.AlterField(
            model_name="agent",
            name="comptes",
            field=models.BooleanField(
                default=True,
                verbose_name="comptes et droits des collègues, liens de pointage",
            ),
        ),
        migrations.AlterField(
            model_name="modeledroits",
            name="comptes",
            field=models.BooleanField(
                default=True,
                verbose_name="comptes et droits des collègues, liens de pointage",
            ),
        ),
    ]
