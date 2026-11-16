"""Lien de pointage des intervenants extérieurs, qui remplace les comptes « pointage seul »."""

import django.db.models.deletion
from django.db import migrations, models


def convertir_acces_pointage_seul(apps, schema_editor):
    """Chaque compte « pointage seul » devient un lien à envoyer : l'intervenant relié garde l'adresse du compte et
    pointe les activités qu'il anime. Les comptes sont désactivés ; l'administration envoie ensuite le lien
    (Administration → Intervenants), après avoir indiqué sa date de fin."""
    Agent = apps.get_model("core", "Agent")
    Intervenant = apps.get_model("core", "Intervenant")
    Activite = apps.get_model("core", "Activite")
    Seance = apps.get_model("core", "Seance")
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    DroitSecteur = apps.get_model("core", "DroitSecteur")
    for intervenant in Intervenant.objects.filter(
        compte__isnull=False, compte__seulement_ses_seances=True
    ).select_related("compte"):
        if not intervenant.email:
            intervenant.email = intervenant.compte.email.lower()
        intervenant.exterieur = True
        intervenant.save(update_fields=["email", "exterieur"])
        activites = set(Activite.objects.filter(intervenant_defaut=intervenant).values_list("pk", flat=True))
        activites |= set(Seance.objects.filter(intervenant=intervenant).values_list("activite_id", flat=True))
        intervenant.activites_pointees.set(activites)
    # Comptes « pointage seul » : désactivés ET sans aucun droit, pour qu'une réactivation ne leur rende pas des
    # droits que « pointage seul » bloquait.
    aucun = {"niveau_general": "aucun", "acces_coordonnees": "aucune", "participants": "aucun", "peut_pointer": False,
             "statistiques": False, "referentiels": False, "parametres": False, "journal": False, "comptes": False,
             "donnees_personnelles": False}
    anciens = Agent.objects.filter(seulement_ses_seances=True)
    DroitSecteur.objects.filter(agent__in=anciens).delete()
    anciens.update(is_active=False, profil=None, **aucun)
    ModeleDroits.objects.filter(seulement_ses_seances=True).exclude(code="intervenant").update(**aucun)
    ModeleDroits.objects.filter(code="intervenant").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0013_sites_et_lieux"),
    ]

    operations = [
        migrations.AddField(
            model_name="feuillepointage",
            name="valide_par_intervenant",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="core.intervenant",
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="activites_pointees",
            field=models.ManyToManyField(
                blank=True,
                related_name="intervenants_pointage",
                to="core.activite",
                verbose_name="activités qu’il pointe",
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="email",
            field=models.EmailField(blank=True, max_length=254, verbose_name="e-mail"),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="jeton_pointage",
            field=models.CharField(
                blank=True, editable=False, max_length=64, null=True, unique=True
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="lien_envoye_le",
            field=models.DateTimeField(
                blank=True, editable=False, null=True, verbose_name="lien envoyé le"
            ),
        ),
        migrations.AddField(
            model_name="intervenant",
            name="lien_valable_jusqu_au",
            field=models.DateField(
                blank=True, null=True, verbose_name="lien valable jusqu’au"
            ),
        ),
        migrations.AlterField(
            model_name="feuillepointage",
            name="source",
            field=models.CharField(
                choices=[
                    ("en_ligne", "En ligne"),
                    ("hors_connexion", "Hors connexion"),
                    ("lien", "Lien de pointage (intervenant extérieur)"),
                ],
                default="en_ligne",
                max_length=16,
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
                ],
                default="connexion",
                max_length=12,
            ),
        ),
        migrations.RunPython(convertir_acces_pointage_seul, migrations.RunPython.noop),
    ]
