"""Rappel affiché à la fin d'une mise à jour (deploy/upgrade.sh) : des comptes se connectent sans code de sécurité, ce
qui n'est permis que depuis le réseau de la collectivité ou une tablette reconnue, et ce réseau n'est pas renseigné.

    seniors-manage verifier_comptes_sans_code      (n'écrit rien s'il n'y a rien à faire)"""

from django.core.management.base import BaseCommand

from core.permissions import comptes_sans_code
from core.security import plages_collectivite


class Command(BaseCommand):
    help = "Rappelle de renseigner le réseau de la collectivité si des comptes sont dispensés du code de sécurité."

    def handle(self, *args, **options):
        comptes = [] if plages_collectivite() else comptes_sans_code()
        if not comptes:
            return
        self.stdout.write(
            f"{len(comptes)} compte(s) dispensé(s) du code de sécurité, et le réseau de la collectivité n'est pas "
            "renseigné : ces collègues ne peuvent se connecter que depuis une tablette reconnue. À remplir dans "
            "l'application : Administration, « Sécurité des connexions », « Réseau de la collectivité ».")
