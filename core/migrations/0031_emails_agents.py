"""Version 1.5.2 : e-mails aux collègues par la file d'envoi (compte destinataire), demandes « mot de passe oublié »
en attente (empreinte de l'adresse seulement) et comptées par adresse IP.

Ajout d'une table, d'une colonne facultative et d'un choix : l'ancienne version fonctionne avec (deploy/rollback.sh
retire de la file les e-mails aux collègues qu'elle ne saurait pas envoyer).
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0030_effacer_motifs_seances_anonymisees"),
    ]

    operations = [
        migrations.CreateModel(
            name="DemandeMotDePasse",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("empreinte", models.CharField(max_length=64)),
                ("demandee_le", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["pk"],
            },
        ),
        migrations.AddField(
            model_name="emailenfile",
            name="agent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="tentativeconnexion",
            name="objet",
            field=models.CharField(
                choices=[
                    ("connexion", "Connexion"),
                    ("annulation", "Lien d'annulation"),
                    ("pointage", "Lien de pointage"),
                    ("mot_de_passe", "Mot de passe oublié"),
                ],
                default="connexion",
                max_length=12,
            ),
        ),
    ]
