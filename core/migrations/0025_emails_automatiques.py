"""E-mails créés par l'administration (à l'inscription, avant ou après les séances) et trace de leurs envois.
Deux tables nouvelles, rien ne change dans les tables existantes : l'ancienne version fonctionne avec."""

import django.core.validators
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0024_double_authentification_par_profil"),
    ]

    operations = [
        migrations.CreateModel(
            name="EmailAutomatique",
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
                    "uuid",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                (
                    "nom",
                    models.CharField(
                        max_length=80, unique=True, verbose_name="nom de l’e-mail"
                    ),
                ),
                (
                    "moment",
                    models.CharField(
                        choices=[
                            ("inscription", "À l’inscription"),
                            ("avant", "Avant la séance"),
                            ("apres", "Après la séance"),
                        ],
                        default="avant",
                        max_length=12,
                        verbose_name="moment de l’envoi",
                    ),
                ),
                (
                    "delai",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        null=True,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(168),
                        ],
                        verbose_name="délai",
                    ),
                ),
                (
                    "unite",
                    models.CharField(
                        choices=[("heures", "heures"), ("jours", "jours")],
                        default="jours",
                        max_length=6,
                        verbose_name="unité du délai",
                    ),
                ),
                (
                    "destinataires",
                    models.CharField(
                        choices=[
                            ("inscrits", "Toutes les personnes inscrites"),
                            ("presents", "Les personnes venues (pointées présentes)"),
                            (
                                "absents",
                                "Les personnes inscrites qui ne sont pas venues (pointées absentes)",
                            ),
                        ],
                        default="inscrits",
                        max_length=10,
                        verbose_name="destinataires",
                    ),
                ),
                (
                    "portee",
                    models.CharField(
                        choices=[
                            ("toutes", "Toutes les activités"),
                            ("sites", "Les activités de certains sites"),
                            ("activites", "Certaines activités"),
                        ],
                        default="toutes",
                        max_length=10,
                        verbose_name="activités concernées",
                    ),
                ),
                ("sujet", models.CharField(max_length=200, verbose_name="objet")),
                ("corps", models.TextField(max_length=4000, verbose_name="texte")),
                (
                    "actif",
                    models.BooleanField(
                        default=True, verbose_name="envoyer cet e-mail"
                    ),
                ),
                (
                    "actif_depuis",
                    models.DateTimeField(blank=True, editable=False, null=True),
                ),
                (
                    "copie_service",
                    models.BooleanField(
                        default=False,
                        verbose_name="mettre l’adresse générique du service en copie",
                    ),
                ),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("modifie_le", models.DateTimeField(auto_now=True)),
                (
                    "activites",
                    models.ManyToManyField(
                        blank=True,
                        related_name="+",
                        to="core.activite",
                        verbose_name="activités",
                    ),
                ),
                (
                    "cree_par",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "modifie_par",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "sites",
                    models.ManyToManyField(
                        blank=True,
                        related_name="+",
                        to="core.ensemble",
                        verbose_name="sites",
                    ),
                ),
            ],
            options={
                "verbose_name": "e-mail automatique",
                "ordering": ["nom"],
            },
        ),
        migrations.CreateModel(
            name="EnvoiAutomatique",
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
                ("le", models.DateTimeField()),
                (
                    "email",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="envois",
                        to="core.emailautomatique",
                    ),
                ),
                (
                    "participant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="core.participant",
                    ),
                ),
                (
                    "seance",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="core.seance",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("email", "participant", "seance"),
                        name="envoi_automatique_unique",
                    )
                ],
            },
        ),
    ]
