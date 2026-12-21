"""Alertes de panne (audit du 21 décembre 2026, EXP-01) : adresses qui reçoivent les alertes, réglées dans « Régler
les paramètres ».

Ajout d'un champ avec une valeur en base : l'ancienne version fonctionne avec.
"""

import core.models.parametres
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_rappel_renouvellement"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametres",
            name="adresses_alertes",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=500,
                validators=[core.models.parametres.valider_adresses],
                verbose_name="adresses qui reçoivent les alertes de panne",
            ),
        ),
    ]
