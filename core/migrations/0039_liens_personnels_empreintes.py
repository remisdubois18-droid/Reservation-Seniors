"""Liens personnels : seule l'empreinte du jeton reste en base (audit du 21 décembre 2026, PUB-05), lien de pointage
plafonné et suivi (PUB-04), table des essais par adresse IP mieux indexée (PUB-06).

- Participant : le jeton gardé en clair (jeton_annulation) est remplacé par un sel et l'empreinte d'un nouveau jeton,
  fabriqué par HMAC avec la clé du serveur (core/jetons.py). Le lien déjà parti dans un e-mail, s'il fonctionne encore,
  reste accepté jusqu'à la fin de sa validité : son empreinte est gardée (lien_ancienne_empreinte), avec la date de sa
  dernière séance, figée. Les e-mails pas encore partis porteront le nouveau lien, mis au moment de l'envoi.
- Intervenant : l'empreinte du jeton de pointage est gardée à la place du jeton ; le lien déjà envoyé fonctionne
  jusqu'à sa date de fin (au plus la durée maximale après son envoi) ou jusqu'au prochain envoi.
- Texte des e-mails gardés : plus aucun lien personnel en clair (« [lien personnel, masqué] »), sauf dans un e-mail de
  lien de pointage pas encore parti (vérifié avant son envoi, masqué juste après).
- Conversion : core/conversion_jetons.py, refaite après chaque « migrate » (retour arrière du code seul).
- Parametres.lien_pointage_mois_max : 4 mois par défaut, réglé par l'administrateur.

Les anciennes colonnes jeton_annulation et jeton_pointage, vidées, restent dans la base : l'ancienne version
fonctionne avec (les liens envoyés depuis la mise à jour ne fonctionnent alors pas ; les suivants, si).
"""

import django.core.validators
from django.db import migrations, models


def convertir(apps, schema_editor):
    # Même conversion que celle refaite après chaque « migrate » (retour arrière du code seul) : core/conversion_jetons.py
    from core import conversion_jetons

    conversion_jetons.convertir(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0038_lien_personnel_limite"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="tentativeconnexion",
            name="core_tentat_ip_14c372_idx",
        ),
        migrations.AddField(
            model_name="emailenfile",
            name="lien_empreinte",
            field=models.CharField(
                blank=True, db_default="", db_index=True, default="", max_length=64
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="lien_utilise_le",
            field=models.DateTimeField(
                blank=True, editable=False, null=True, verbose_name="lien utilisé le"
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="pointage_empreinte",
            field=models.CharField(
                blank=True, editable=False, max_length=64, null=True, unique=True
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="pointage_sel",
            field=models.CharField(
                blank=True, editable=False, max_length=32, null=True
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="lien_pointage_mois_max",
            field=models.PositiveSmallIntegerField(
                db_default=4,
                default=4,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(12),
                ],
                verbose_name="durée maximale du lien de pointage (mois)",
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="lien_ancienne_derniere_seance",
            field=models.DateField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="participant",
            name="lien_ancienne_empreinte",
            field=models.CharField(
                blank=True, db_index=True, editable=False, max_length=64, null=True
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="lien_empreinte",
            field=models.CharField(
                blank=True, editable=False, max_length=64, null=True, unique=True
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="lien_sel",
            field=models.CharField(
                blank=True, editable=False, max_length=32, null=True
            ),
        ),
        migrations.AddIndex(
            model_name="tentativeconnexion",
            index=models.Index(
                fields=["ip", "objet", "le"], name="core_tentat_ip_objet_le"
            ),
        ),
        # Pas de retour en arrière possible : les jetons d'avant ne sont plus nulle part.
        migrations.RunPython(convertir, migrations.RunPython.noop),
        # Colonnes vidées, retirées du modèle seulement : l'ancienne version fonctionne avec.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.RemoveField(model_name="intervenant", name="jeton_pointage"),
                migrations.RemoveField(model_name="participant", name="jeton_annulation"),
            ],
        ),
    ]
