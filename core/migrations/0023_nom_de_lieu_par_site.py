"""Nom de lieu propre à chaque site : deux sites peuvent avoir chacun leur « Salle 1 » (deux lieux distincts). La
règle « un seul lieu de ce nom par site » est vérifiée à l'enregistrement (LieuForm). Seule la contrainte
d'unicité sur tout le service est retirée : l'ancienne version de l'application fonctionne avec."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0022_role_agent_sans_note"),
    ]

    operations = [
        migrations.AlterField(
            model_name="lieu",
            name="nom",
            field=models.CharField(max_length=120, verbose_name="nom"),
        ),
    ]
