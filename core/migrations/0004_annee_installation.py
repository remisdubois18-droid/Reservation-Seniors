"""À l'installation, l'année en cours est notée comme déjà « basculée » (RG-26) : la première désactivation des
fiches non renouvelées aura lieu au 1er janvier suivant, jamais le jour de la mise en service."""

from django.db import migrations
from django.utils import timezone


def marquer(apps, schema_editor):
    Parametres = apps.get_model("core", "Parametres")
    parametres, _ = Parametres.objects.get_or_create(pk=1)
    if parametres.derniere_bascule_annuelle is None:
        parametres.derniere_bascule_annuelle = timezone.localdate().year
        parametres.save(update_fields=["derniere_bascule_annuelle"])


class Migration(migrations.Migration):
    dependencies = [("core", "0003_ouverture_heure")]
    operations = [migrations.RunPython(marquer, migrations.RunPython.noop)]
