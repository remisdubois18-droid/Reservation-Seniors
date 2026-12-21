"""Audit du 21 décembre 2026 (DRO-06) : adresse e-mail du délégué à la protection des données, qui
reçoit avec les administrateurs un avis à chaque changement d'un texte d'e-mail. Vide par défaut (rien d'inventé) :
seuls les administrateurs sont alors prévenus. db_default : l'ancienne version fonctionne avec."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0040_limitation_et_opposition"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametres",
            name="adresse_dpo",
            field=models.EmailField(
                blank=True,
                db_default="",
                default="",
                max_length=254,
                verbose_name="adresse e-mail du délégué à la protection des données",
            ),
        ),
    ]
