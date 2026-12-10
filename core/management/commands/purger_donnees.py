"""Durées de conservation (RG-27) : applique-les tout de suite, ou, avec --essai, compte ce qui serait traité."""

from django.core.management.base import BaseCommand

from core.services import conservation


class Command(BaseCommand):
    help = (
        "Applique les durées de conservation : séances sans les noms, fiches et adhésions trop anciennes supprimées. "
        "--essai : compte seulement, sans rien modifier."
    )

    def add_arguments(self, parser):
        parser.add_argument("--essai", action="store_true", help="compter ce qui serait traité, sans rien modifier")

    def handle(self, *args, **options):
        if options["essai"]:
            bilan = conservation.bilan()
            self.stdout.write(
                f"Données d’avant le {bilan['limite']:%d/%m/%Y} : {bilan['seances']} séance(s) perdraient les noms, "
                f"{bilan['fiches']} fiche(s) et {bilan['adhesions']} adhésion(s) seraient supprimées. "
                "Rien n’a été modifié."
            )
            return
        self.stdout.write(conservation.resume(conservation.appliquer()))
