"""Durée de conservation des données des participants (24 mois, réglable) et page « Vos données personnelles ».

- Paramètres : la durée est active dès la mise à jour (24 mois, fixés par le délégué à la protection des données) ;
  le texte de la page publique reprend sa mention d'information. Valeurs par défaut gardées dans la base :
  l'ancienne version de l'application, qui ne connaît pas ces colonnes, écrit encore les paramètres.
- L'ancien réglage « conservation des fiches désactivées » n'est plus utilisé : il est retiré du modèle seulement,
  sa colonne reste (l'ancienne version la lit encore).
- Séances : date d'effacement des noms et nombres gardés pour les statistiques (vides tant que la séance n'est pas
  concernée).
"""

import django.core.validators
from django.db import migrations, models

MENTION_INFORMATION = (
    "Qui est responsable de vos données ?\n"
    "La Ville de Montluçon est le responsable du traitement.\n\n"
    "Pourquoi vos données sont-elles utilisées ?\n"
    "Ces traitements sont nécessaires pour organiser et gérer les inscriptions aux activités proposées par la "
    "structure. La base légale est l’intérêt légitime du responsable de traitement.\n\n"
    "Quelles données ?\n"
    "Nom et prénom de la personne concernée, date et horaire de l’activité.\n\n"
    "Qui y a accès ?\n"
    "Les agents habilités de la maison des aînés.\n\n"
    "Combien de temps ?\n"
    "Les données d’inscription aux activités sont conservées 24 mois après la date.\n\n"
    "Quels sont vos droits ?\n"
    "Pour toute question : contactez la maison des aînés. Vous pouvez aussi contacter le délégué à la protection des "
    "données de la collectivité : dpo@mairie-montlucon.fr\n"
    "Vous pouvez demander l’accès à vos données, leur rectification, leur effacement, la limitation de leur "
    "utilisation, ou vous opposer à leur traitement, en contactant la maison des aînés. Si vous estimez que vos "
    "droits ne sont pas respectés, vous pouvez saisir la CNIL (www.cnil.fr). Aucune décision automatisée n’est prise "
    "à partir de vos données."
)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0025_emails_automatiques"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.RemoveField(model_name="parametres", name="conservation_fiches_mois")],
        ),
        migrations.AddField(
            model_name="parametres",
            name="conservation_participants_mois",
            field=models.PositiveSmallIntegerField(
                db_default=24,
                default=24,
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(120),
                ],
                verbose_name="conservation des données des participants (mois)",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="mention_information",
            field=models.TextField(
                db_default=MENTION_INFORMATION,
                default=MENTION_INFORMATION,
                max_length=6000,
                verbose_name="texte « Vos données personnelles »",
            ),
        ),
        migrations.AddField(
            model_name="seance",
            name="anonymisee_le",
            field=models.DateTimeField(blank=True, null=True, verbose_name="noms effacés le"),
        ),
        migrations.AddField(
            model_name="seance",
            name="inscrits_anonymes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="seance",
            name="presents_anonymes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="seance",
            name="absents_anonymes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
