"""Version 1.4.2 : profil « DPO » et demandes des personnes sur leurs données, depuis leur lien personnel.

- Table des demandes (core.DemandeDonnees).
- Profil préréglé « DPO » : seulement « Données personnelles » (ni séances, ni fiches, ni coordonnées, ni pointage,
  ni statistiques, ni journal, ni comptes). Ajouté seulement si aucun profil n'a déjà le code « dpo » ou le nom
  « DPO ». Aucun compte existant ne change de droits.

Réversible : le retour supprime la table, et le profil s'il n'a pas été modifié entre-temps (les comptes qui l'ont
gardent exactement leurs droits, comme pour tout profil supprimé). L'ancienne version fonctionne avec un profil
« DPO » resté en place.
"""

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


DPO = {
    "niveau_general": "aucun",
    "acces_coordonnees": "aucune",
    "participants": "aucun",
    "peut_pointer": False,
    "statistiques": False,
    "referentiels": False,
    "parametres": False,
    "journal": False,
    "comptes": False,
    "donnees_personnelles": True,
}
DESCRIPTION = (
    "Délégué à la protection des données : répond aux demandes des personnes sur leurs données (copie, correction, "
    "effacement). Ni séances, ni fiches, ni statistiques, ni journal. Compte créé par l’administrateur seulement."
)


def ajouter_profil(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    if ModeleDroits.objects.filter(code="dpo").exists() or ModeleDroits.objects.filter(nom__iexact="DPO").exists():
        return
    dernier = ModeleDroits.objects.order_by("-ordre").first()
    ModeleDroits.objects.create(code="dpo", nom="DPO", description=DESCRIPTION,
                                ordre=(dernier.ordre + 1) if dernier else 1, double_authentification=True, **DPO)


def retirer_profil(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    ModeleDroits.objects.filter(code="dpo", nom="DPO", description=DESCRIPTION, **DPO).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0026_conservation_et_mention_information"),
    ]

    operations = [
        migrations.CreateModel(
            name="DemandeDonnees",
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
                    "type",
                    models.CharField(
                        choices=[
                            ("copie", "Copie de ses données"),
                            ("correction", "Correction d’une information"),
                            ("effacement", "Effacement de ses données"),
                        ],
                        max_length=12,
                        verbose_name="demande",
                    ),
                ),
                (
                    "precisions",
                    models.TextField(
                        blank=True,
                        max_length=1000,
                        verbose_name="précisions de la personne",
                    ),
                ),
                (
                    "recue_le",
                    models.DateTimeField(db_index=True, verbose_name="reçue le"),
                ),
                (
                    "traitee_le",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="traitée le"
                    ),
                ),
                (
                    "traitee_par_nom",
                    models.CharField(
                        blank=True, max_length=150, verbose_name="traitée par"
                    ),
                ),
                (
                    "participant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="demandes_donnees",
                        to="core.participant",
                    ),
                ),
                (
                    "traitee_par",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "demande sur les données personnelles",
                "ordering": ["-recue_le", "-id"],
                "indexes": [
                    models.Index(
                        fields=["traitee_le", "recue_le"],
                        name="demande_donnees_a_traiter",
                    )
                ],
            },
        ),
        migrations.RunPython(ajouter_profil, retirer_profil),
    ]
