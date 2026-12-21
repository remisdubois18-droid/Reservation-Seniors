"""Version 1.5.0 : rappel du renouvellement de fin d'année (date et destinataires réglables, un e-mail par an).

Ajout de champs avec une valeur en base : l'ancienne version fonctionne avec.
"""

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0028_agent_sans_donnees_personnelles"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametres",
            name="dernier_rappel_renouvellement",
            field=models.PositiveSmallIntegerField(
                blank=True, editable=False, null=True
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="rappel_renouvellement_destinataires",
            field=models.CharField(
                choices=[
                    ("comptes", "Les collègues qui peuvent préparer le renouvellement"),
                    ("service", "L’adresse générique du service"),
                    ("les_deux", "Les deux"),
                    ("aucun", "Personne (pas d’e-mail de rappel)"),
                ],
                db_default="comptes",
                default="comptes",
                max_length=10,
                verbose_name="rappel du renouvellement : destinataires",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="rappel_renouvellement_jour",
            field=models.PositiveSmallIntegerField(
                db_default=20,
                default=20,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(31),
                ],
                verbose_name="rappel du renouvellement : jour",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="rappel_renouvellement_mois",
            field=models.PositiveSmallIntegerField(
                db_default=12,
                default=12,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(12),
                ],
                verbose_name="rappel du renouvellement : mois",
            ),
        ),
    ]
