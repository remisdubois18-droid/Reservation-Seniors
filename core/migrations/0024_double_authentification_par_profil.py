"""Double authentification réglable par profil : obligatoire pour tous les profils existants (rien ne change tant
qu'un administrateur ne la rend pas facultative pour un profil limité au pointage). Valeur par défaut gardée dans
la base : l'ancienne version de l'application, qui ne connaît pas cette colonne, crée encore des profils."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_nom_de_lieu_par_site"),
    ]

    operations = [
        migrations.AddField(
            model_name="modeledroits",
            name="double_authentification",
            field=models.BooleanField(
                db_default=True,
                default=True,
                verbose_name="double authentification obligatoire",
            ),
        ),
    ]
