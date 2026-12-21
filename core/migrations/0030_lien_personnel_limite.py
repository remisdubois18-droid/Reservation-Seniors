"""Lien personnel des e-mails à durée limitée, e-mail de confirmation d'une annulation faite avec le lien.

- Participant.lien_derniere_seance : dernière séance citée dans un e-mail contenant le lien. Pour les fiches
  existantes, c'est la date de leur dernière séance (inscription, liste d'attente ou retrait) : le lien déjà reçu
  fonctionne encore la durée réglée après elle, puis plus jamais. Une fiche sans inscription n'a jamais reçu de lien.
- Parametres.lien_personnel_jours : 30 jours par défaut, réglable par le DPO ou l'administrateur.
- Nouvel e-mail « Confirmation d'une annulation faite avec le lien », modifiable dans « Régler les e-mails ».

Ajout de champs avec une valeur en base (ou vides) : l'ancienne version fonctionne avec.
"""

import django.core.validators
from django.db import migrations, models
from django.db.models import Max

SUJET = "Annulation enregistrée : {activite} du {date}"
CORPS = (
    "Bonjour {prenom},\n\n"
    "Votre annulation est bien enregistrée pour la séance suivante :\n{seances}\n\n"
    "Si vous n’êtes pas à l’origine de cette annulation, ou pour vous inscrire à nouveau, contactez le {service}."
    "\n\n{service}"
)


def remplir(apps, schema_editor):
    ModeleEmail = apps.get_model("core", "ModeleEmail")
    Participant = apps.get_model("core", "Participant")
    ModeleEmail.objects.get_or_create(
        code="annulation_par_lien", defaults={"sujet": SUJET, "corps": CORPS, "copie_service": False}
    )
    fiches = (
        Participant.objects.filter(jeton_annulation__isnull=False, anonymise_le__isnull=True)
        .annotate(derniere=Max("inscriptions__seance__date"))
        .filter(derniere__isnull=False)
        .values_list("pk", "derniere")
    )
    for pk, derniere in fiches.iterator():
        Participant.objects.filter(pk=pk).update(lien_derniere_seance=derniere)


def retirer(apps, schema_editor):
    apps.get_model("core", "ModeleEmail").objects.filter(code="annulation_par_lien").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_rappel_renouvellement"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametres",
            name="lien_personnel_jours",
            field=models.PositiveSmallIntegerField(
                db_default=30,
                default=30,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(365),
                ],
                verbose_name="validité du lien personnel des e-mails (jours après la dernière séance citée)",
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="lien_derniere_seance",
            field=models.DateField(blank=True, editable=False, null=True),
        ),
        migrations.AlterField(
            model_name="modeleemail",
            name="code",
            field=models.CharField(
                choices=[
                    ("inscription_confirmee", "Confirmation d’inscription"),
                    ("rappel_seance", "Rappel avant la séance"),
                    ("inscrit_depuis_attente", "Inscription depuis la liste d’attente"),
                    ("seance_modifiee", "Modification de séance"),
                    ("seance_annulee", "Annulation de séance"),
                    ("annulation_par_lien", "Confirmation d’une annulation faite avec le lien"),
                ],
                max_length=30,
                unique=True,
            ),
        ),
        migrations.RunPython(remplir, retirer),
    ]
