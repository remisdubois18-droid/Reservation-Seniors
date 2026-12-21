"""Version 1.5.1 : contact technique et suppléant, renseignés par le Service dans « Régler les paramètres ».

Ajout de champs avec une valeur en base : l'ancienne version fonctionne avec.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0032_coordonnees_et_accessibilite"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametres",
            name="contact_technique",
            field=models.CharField(
                blank=True,
                db_default="",
                max_length=200,
                verbose_name="contact technique",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="suppleant_technique",
            field=models.CharField(
                blank=True,
                db_default="",
                max_length=200,
                verbose_name="suppléant du contact technique",
            ),
        ),
    ]
