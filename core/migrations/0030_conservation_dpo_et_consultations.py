"""Conservation réglée par le délégué à la protection des données, journal des consultations (audit du 21/12/2026).

- Durées sans valeur par défaut (journal des consultations, comptes et intervenants désactivés, minimum de la durée
  des participants) : vides, rien n'est supprimé tant que le DPO ne les a pas renseignées.
- Date de désactivation des comptes et des intervenants : ceux déjà désactivés comptent à partir de cette mise à jour
  (leur date réelle n'est pas connue).
- Nom du compte visé, recopié dans le journal à la suppression du compte.
- Journal des consultations des fiches.

Ajout de champs vides ou avec une valeur en base et d'une table : l'ancienne version fonctionne avec.
"""

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def dater_les_desactivations(apps, schema_editor):
    maintenant = timezone.now()
    apps.get_model("core", "Agent").objects.filter(is_active=False, desactive_le__isnull=True).update(
        desactive_le=maintenant)
    apps.get_model("core", "Intervenant").objects.filter(actif=False, desactive_le__isnull=True).update(
        desactive_le=maintenant)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_rappel_renouvellement"),
    ]

    operations = [
        migrations.AddField(
            model_name="agent",
            name="desactive_le",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="evenement",
            name="cible_libelle",
            field=models.CharField(
                blank=True, db_default="", default="", max_length=150
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="desactive_le",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="parametres",
            name="conservation_comptes_desactives_mois",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="conservation des comptes désactivés (mois)",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="conservation_consultations_mois",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="conservation du journal des consultations (mois)",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="conservation_intervenants_inactifs_mois",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="conservation des intervenants désactivés (mois)",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="conservation_participants_minimum_mois",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(120),
                ],
                verbose_name="durée de conservation des participants : minimum accepté (mois)",
            ),
        ),
        migrations.AlterField(
            model_name="parametres",
            name="conservation_journal_mois",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="conservation du journal des actions (mois)",
            ),
        ),
        migrations.CreateModel(
            name="Consultation",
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
                ("le", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("agent_libelle", models.CharField(blank=True, max_length=150)),
                (
                    "type",
                    models.CharField(
                        choices=[
                            ("fiche", "Fiche d’un participant"),
                            ("modification", "Modification d’une fiche"),
                            ("liste", "Liste des participants"),
                            ("a_contacter", "Personnes à contacter"),
                            (
                                "rgpd_recherche",
                                "Recherche d’une personne (données personnelles)",
                            ),
                            ("rgpd_fiche", "Fiche « données personnelles »"),
                            ("export", "Export des données d’une personne"),
                        ],
                        max_length=16,
                        verbose_name="écran",
                    ),
                ),
                (
                    "nombre",
                    models.PositiveIntegerField(
                        default=1, verbose_name="nombre de fiches montrées"
                    ),
                ),
                (
                    "agent",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "participant",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="core.participant",
                    ),
                ),
            ],
            options={
                "verbose_name": "consultation de fiches",
                "ordering": ["-le", "-id"],
                "indexes": [
                    models.Index(
                        fields=["agent", "le"], name="core_consul_agent_i_ed532f_idx"
                    ),
                    models.Index(
                        fields=["participant", "le"],
                        name="core_consul_partici_eaac50_idx",
                    ),
                ],
            },
        ),
        migrations.RunPython(dater_les_desactivations, migrations.RunPython.noop),
    ]
