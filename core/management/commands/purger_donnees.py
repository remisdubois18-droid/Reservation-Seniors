"""Suppression / anonymisation selon les durées de conservation (RG-27). Inactive tant qu'elles ne sont pas réglées."""

from django.core.management.base import BaseCommand

from core.services import annee


class Command(BaseCommand):
    help = "Anonymise les fiches désactivées et supprime le journal au-delà des durées de conservation."

    def handle(self, *args, **options):
        rapport = annee.purger()
        if not rapport["actif"]:
            self.stdout.write("Durées de conservation non réglées : rien n'est supprimé (à fixer avec le DPO).")
        else:
            self.stdout.write(str(rapport))
