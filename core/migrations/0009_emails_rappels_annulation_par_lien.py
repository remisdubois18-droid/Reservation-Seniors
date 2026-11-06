"""E-mails de confirmation et de rappel, réglages des e-mails, lien personnel d'annulation."""

import django.core.validators
from django.db import migrations, models
from django.db.models.functions import Replace


NOUVEAUX = [
    (
        "inscription_confirmee",
        "Votre inscription : {activite}",
        "Bonjour {prenom} {nom},\n\n"
        "Votre inscription à l’activité {activite} est bien enregistrée :\n{seances}\n\n"
        "{annulation}\n\n"
        "À bientôt,\n{service}",
        None,
    ),
    (
        "rappel_seance",
        "Rappel : {activite} le {date} à {heure}",
        "Bonjour {prenom} {nom},\n\n"
        "Nous vous rappelons que vous êtes inscrit(e) à l’activité {activite} :\n"
        "le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "{annulation}\n\n"
        "À bientôt,\n{service}",
        24,
    ),
]
ANCIENNE_PHRASE = "Si vous ne pouvez pas venir, merci de prévenir le {service} au plus vite."


def creer_modeles(apps, schema_editor):
    ModeleEmail = apps.get_model("core", "ModeleEmail")
    for code, sujet, corps, delai in NOUVEAUX:
        # Copie au service désactivée par défaut : un message par inscription et par rappel encombrerait sa boîte.
        ModeleEmail.objects.get_or_create(
            code=code, defaults={"sujet": sujet, "corps": corps, "copie_service": False, "delai_heures": delai}
        )
    # Texte d'origine jamais modifié : la personne inscrite depuis la liste d'attente reçoit aussi le lien.
    attente = ModeleEmail.objects.filter(code="inscrit_depuis_attente", modifie_par__isnull=True).first()
    if attente is not None and ANCIENNE_PHRASE in attente.corps:
        attente.corps = attente.corps.replace(ANCIENNE_PHRASE, "{annulation}")
        attente.save(update_fields=["corps"])


def retirer_modeles(apps, schema_editor):
    ModeleEmail = apps.get_model("core", "ModeleEmail")
    ModeleEmail.objects.filter(code__in=[code for code, *_ in NOUVEAUX]).delete()
    ModeleEmail.objects.filter(code="inscrit_depuis_attente", corps__contains="{annulation}").update(
        corps=Replace("corps", models.Value("{annulation}"), models.Value(ANCIENNE_PHRASE))
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_parametres_points_ouverts"),
    ]

    operations = [
        migrations.AddField(
            model_name="inscription",
            name="rappel_le",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="rappel traité le"
            ),
        ),
        migrations.AddField(
            model_name="inscription",
            name="retire_par_la_personne",
            field=models.BooleanField(
                default=False, verbose_name="annulé par la personne (lien de l'e-mail)"
            ),
        ),
        migrations.AddField(
            model_name="modeleemail",
            name="actif",
            field=models.BooleanField(default=True, verbose_name="envoyer cet e-mail"),
        ),
        migrations.AddField(
            model_name="modeleemail",
            name="copie_service",
            field=models.BooleanField(
                default=True,
                verbose_name="mettre l'adresse générique du service en copie",
            ),
        ),
        migrations.AddField(
            model_name="modeleemail",
            name="delai_heures",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(168),
                ],
                verbose_name="envoyé combien d'heures avant le début de la séance",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="annulation_par_lien",
            field=models.BooleanField(
                default=True,
                verbose_name="les participants peuvent annuler leur venue avec le lien personnel de leurs e-mails",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="annulation_tardive_lien",
            field=models.CharField(
                choices=[
                    ("a_qualifier", "À qualifier par un agent (justifiée ou non)"),
                    ("justifiee", "Justifiée d’office"),
                    (
                        "non_justifiee",
                        "Non justifiée d’office (compte comme une absence)",
                    ),
                ],
                default="a_qualifier",
                max_length=14,
                verbose_name="annulation avec le lien après le délai de retrait",
            ),
        ),
        migrations.AddField(
            model_name="participant",
            name="jeton_annulation",
            field=models.CharField(
                blank=True, editable=False, max_length=64, null=True, unique=True
            ),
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
                ],
                max_length=30,
                unique=True,
            ),
        ),
        migrations.RunPython(creer_modeles, retirer_modeles),
    ]
