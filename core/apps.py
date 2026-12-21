from django.apps import AppConfig
from django.db.models.signals import post_migrate


def convertir_jetons_en_clair(sender, apps, **kwargs):
    """Après chaque « migrate » (donc à chaque mise à jour) : les jetons qu'une version précédente remise en service
    aurait écrits en clair sont convertis (core/conversion_jetons.py, audit du 21 décembre 2026, PUB-05)."""
    from core import conversion_jetons

    try:
        champs = {f.name for f in apps.get_model("core", "Participant")._meta.get_fields()}
    except LookupError:
        return
    if "lien_sel" in champs:  # base au moins à la migration core 0039 (sinon, elle s'en chargera)
        conversion_jetons.convertir(apps)


class CoreConfig(AppConfig):
    name = "core"
    verbose_name = "Socle"

    def ready(self):
        post_migrate.connect(convertir_jetons_en_clair, sender=self, dispatch_uid="core.convertir_jetons_en_clair")
