"""Animateurs désignés par activité ; dépassement des places autorisé à l’ajout sur place (tracé)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0017_roles_expliques"),
    ]

    operations = [
        migrations.AddField(
            model_name="activite",
            name="animateurs",
            field=models.ManyToManyField(
                blank=True,
                related_name="activites_animees",
                to=settings.AUTH_USER_MODEL,
                verbose_name="animateurs de l’activité",
            ),
        ),
        migrations.AddField(
            model_name="inscription",
            name="depassement_autorise_par",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="dépassement des places autorisé par",
            ),
        ),
    ]
