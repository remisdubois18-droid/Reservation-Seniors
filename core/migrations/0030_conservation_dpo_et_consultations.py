"""Conservation réglée par le délégué à la protection des données, journal des consultations (audit du 21/12/2026).

- Durées sans valeur par défaut (journal des consultations, comptes et intervenants désactivés, minimum de la durée
  des participants) : vides, rien n'est supprimé tant que le DPO ne les a pas renseignées.
- Date de désactivation des comptes et des intervenants : ceux déjà désactivés comptent à partir de cette mise à jour
  (leur date réelle n'est pas connue).
- Nom du compte visé, recopié dans le journal à la suppression du compte.
- Journal des consultations des fiches (liens « ON DELETE SET NULL » en base : migration 0031).
- Journal : le nom des intervenants extérieurs est retiré du texte des lignes déjà écrites (remplacé par leur
  identifiant dans les détails quand l'intervenant existe encore).

Ajout de champs vides ou avec une valeur en base et d'une table : l'ancienne version fonctionne avec.
"""

import re

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone

LIEN = "Intervenant extérieur (lien de pointage)"
ENVOYE = re.compile(r"^Lien de pointage envoyé à l’intervenant extérieur (?P<nom>.+)$")
REVOQUE = re.compile(r"^Lien de pointage de l’intervenant extérieur (?P<nom>.+) rendu inutilisable (?P<raison>\(.*\))$")
FICHE = re.compile(r"^Intervenant « (?P<nom>.+) » (?P<quoi>modifié|créé)$")

def sans_nom_d_intervenant(apps, schema_editor):
    Evenement = apps.get_model("core", "Evenement")
    Intervenant = apps.get_model("core", "Intervenant")

    def identifiant(nom, details):
        # Identifiant seulement si le nom désigne un seul intervenant (jamais celui d'un homonyme).
        trouves = list(Intervenant.objects.filter(nom=nom).values_list("uuid", flat=True)[:2])
        details = {cle: valeur for cle, valeur in (details or {}).items() if cle != "nom"}
        if len(trouves) == 1:
            details["intervenant"] = str(trouves[0])
        return details

    for e in Evenement.objects.filter(action__in=("lien_pointage_envoye", "lien_pointage_revoque",
                                                  "intervenant_cree", "intervenant_modifie")):
        for motif, texte in ((ENVOYE, "Lien de pointage envoyé à un intervenant extérieur"),
                             (REVOQUE, "Lien de pointage d’un intervenant extérieur rendu inutilisable {raison}"),
                             (FICHE, "Intervenant {quoi}")):
            trouve = motif.match(e.resume)
            if trouve:
                e.resume = texte.format(**trouve.groupdict())
                e.details = identifiant(trouve["nom"], e.details)
                e.save(update_fields=["resume", "details"])
                break
    for e in Evenement.objects.filter(action="pointage_valide", agent__isnull=True,
                                      agent_libelle__endswith=" (lien de pointage)").exclude(agent_libelle=LIEN):
        e.details = identifiant(e.agent_libelle[: -len(" (lien de pointage)")], e.details)
        e.agent_libelle = LIEN
        e.save(update_fields=["agent_libelle", "details"])
    for e in Evenement.objects.filter(action="seance_modifiee"):
        changements = (e.details or {}).get("changements")
        if isinstance(changements, list) and any(str(c).startswith("Intervenant :") for c in changements):
            e.details["changements"] = ["Intervenant changé" if str(c).startswith("Intervenant :") else c
                                        for c in changements]
            e.save(update_fields=["details"])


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
                            ("absences", "Absences d’une personne"),
                            ("renouvellement", "Préparation du renouvellement"),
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
        migrations.RunPython(sans_nom_d_intervenant, migrations.RunPython.noop),
    ]
