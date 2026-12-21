"""Audit du 21 décembre 2026 (contrôles de Rendevo, avec le chantier 2) : compteur propre aux mots de passe de
l'annuaire, politique de verrouillage de l'annuaire réglée par l'administrateur, essais du compte Microsoft comptés par
adresse IP. Rien n'est modifié dans les données existantes."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0043_consultations_set_null_en_base"),
    ]

    operations = [
        migrations.AddField(
            model_name="agent",
            name="annuaire_bloque_jusqua",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="agent",
            name="echecs_annuaire",
            field=models.PositiveIntegerField(db_default=0, default=0, editable=False),
        ),
        migrations.AddField(
            model_name="parametres",
            name="annuaire_fenetre_verrouillage",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                verbose_name="durée du verrouillage de l’annuaire (minutes)",
            ),
        ),
        migrations.AddField(
            model_name="parametres",
            name="annuaire_seuil_verrouillage",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                verbose_name="seuil de verrouillage de l’annuaire",
            ),
        ),
        migrations.AlterField(
            model_name="tentativeconnexion",
            name="objet",
            field=models.CharField(
                choices=[
                    ("connexion", "Connexion"),
                    ("annulation", "Lien d'annulation"),
                    ("pointage", "Lien de pointage"),
                    ("mot_de_passe", "Mot de passe oublié"),
                    ("microsoft", "Connexion Microsoft"),
                ],
                default="connexion",
                max_length=12,
            ),
        ),
    ]
