"""Version 1.6.0 : sécurité des connexions (audit du 21 décembre 2026, chantier 2).

Numéro de version des sessions et ouverture de l'activation de la double authentification sur le compte ; sessions
ouvertes (liste de « Collègues ») ; essais des appareils reconnus ; frein global aux échecs de connexion ; adresse des
alertes de sécurité et plages du réseau de la collectivité dans les paramètres.

Colonnes ajoutées avec une valeur par défaut en base et tables nouvelles : l'ancienne version fonctionne avec.
"""

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0031_emails_agents"),
    ]

    operations = [
        migrations.CreateModel(
            name="EssaiAppareil",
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
                ("appareil", models.CharField(db_index=True, max_length=32)),
                ("le", models.DateTimeField(db_index=True)),
            ],
        ),
        migrations.CreateModel(
            name="FreinConnexion",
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
                ("dernier_essai", models.DateTimeField(blank=True, null=True)),
                ("derniere_alerte", models.DateTimeField(blank=True, null=True)),
            ],
        ),
        migrations.AddField(
            model_name="agent",
            name="activation_ouverte_le",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="agent",
            name="version_session",
            field=models.PositiveIntegerField(db_default=0, default=0, editable=False),
        ),
        migrations.AddField(
            model_name="parametres",
            name="alerte_securite_email",
            field=models.EmailField(
                blank=True,
                db_default="",
                default="",
                max_length=254,
                verbose_name="adresse qui reçoit les alertes de sécurité",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="reseau_collectivite",
            field=models.TextField(
                blank=True,
                db_default="",
                default="",
                max_length=2000,
                verbose_name="plages d’adresses du réseau de la collectivité",
            ),
        ),
        migrations.CreateModel(
            name="SessionAgent",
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
                (
                    "cle",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("version", models.PositiveIntegerField(default=0)),
                ("ouverte_le", models.DateTimeField()),
                ("derniere_activite", models.DateTimeField()),
                ("ip", models.GenericIPAddressField(blank=True, null=True)),
                ("appareil", models.CharField(blank=True, max_length=80)),
                ("sans_code", models.BooleanField(default=False)),
                (
                    "agent",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sessions_ouvertes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-derniere_activite"],
            },
        ),
    ]
