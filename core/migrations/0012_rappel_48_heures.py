"""Rappel avant la séance : 48 heures avant par défaut (décision de l'auteur), au lieu de 24.

Avec le délai de retrait de 24 h, une annulation faite avec le lien du rappel dans les 24 h qui suivent son envoi
n'est pas tardive. Un délai déjà réglé à une autre valeur que 24 n'est pas touché.
"""

from django.db import migrations


def vers_48(apps, schema_editor):
    apps.get_model("core", "ModeleEmail").objects.filter(code="rappel_seance", delai_heures=24).update(delai_heures=48)


def vers_24(apps, schema_editor):
    apps.get_model("core", "ModeleEmail").objects.filter(code="rappel_seance", delai_heures=48).update(delai_heures=24)


class Migration(migrations.Migration):
    dependencies = [("core", "0011_copie_au_service")]
    operations = [migrations.RunPython(vers_48, vers_24)]
