"""Chantier 9 (audit du 21/12/2026, RGP-01) : le motif d'annulation d'une séance est un texte libre (souvent la maladie
de l'intervenant). Il est désormais effacé quand la séance perd les noms des personnes (core/services/conservation.py).
Cette migration l'efface aussi des séances qui les avaient déjà perdus.

Sans retour : le texte effacé ne revient pas (le retour ne fait rien). L'ancienne version fonctionne avec.
"""

from django.db import migrations


def effacer(apps, schema_editor):
    Seance = apps.get_model("core", "Seance")
    Seance.objects.filter(anonymisee_le__isnull=False).exclude(motif_annulation="").update(motif_annulation="")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0029_rappel_renouvellement"),
    ]

    operations = [
        migrations.RunPython(effacer, migrations.RunPython.noop),
    ]
