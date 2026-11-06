"""Lien d'annulation créé avec la fiche, séance des e-mails de rappel, essais comptés par objet."""

import secrets

import core.models.participants
import django.db.models.deletion
from django.db import migrations, models


def creer_jetons(apps, schema_editor):
    # Fiches existantes (non anonymisées) : un jeton chacune, comme les fiches créées désormais.
    Participant = apps.get_model("core", "Participant")
    for pk in Participant.objects.filter(jeton_annulation__isnull=True, anonymise_le__isnull=True).values_list(
        "pk", flat=True
    ):
        Participant.objects.filter(pk=pk).update(jeton_annulation=secrets.token_urlsafe(32))


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0009_emails_rappels_annulation_par_lien"),
    ]

    operations = [
        migrations.AddField(
            model_name="emailenfile",
            name="seance",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="core.seance",
            ),
        ),
        migrations.AddField(
            model_name="tentativeconnexion",
            name="objet",
            field=models.CharField(
                choices=[
                    ("connexion", "Connexion"),
                    ("annulation", "Lien d'annulation"),
                ],
                default="connexion",
                max_length=12,
            ),
        ),
        migrations.AlterField(
            model_name="emailenfile",
            name="statut",
            field=models.CharField(
                choices=[
                    ("a_envoyer", "À envoyer"),
                    ("envoye", "Envoyé"),
                    ("echec", "Échec définitif"),
                    (
                        "inutile",
                        "Plus utile (séance commencée, annulée ou venue annulée)",
                    ),
                ],
                default="a_envoyer",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="participant",
            name="jeton_annulation",
            field=models.CharField(
                blank=True,
                default=core.models.participants.nouveau_jeton,
                editable=False,
                max_length=64,
                null=True,
                unique=True,
            ),
        ),
        migrations.RunPython(creer_jetons, migrations.RunPython.noop),
    ]
