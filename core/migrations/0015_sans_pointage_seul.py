"""Comptes « pointage seul » retirés (le lien de pointage les remplace, migration 0014)."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("core", "0014_lien_de_pointage")]
    operations = [
        migrations.RemoveField(
            model_name="agent",
            name="seulement_ses_seances",
        ),
        migrations.RemoveField(
            model_name="intervenant",
            name="compte",
        ),
        migrations.RemoveField(
            model_name="modeledroits",
            name="seulement_ses_seances",
        ),
    ]
