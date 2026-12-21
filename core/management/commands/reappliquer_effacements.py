"""Refait les anonymisations notées hors de la base (core/services/effacements.py), après la restauration d'une
copie de sécurité. Lancée automatiquement à la fin de scripts/restore.sh ; peut être relancée sans risque (une
fiche déjà anonymisée n'est pas touchée).

    seniors-manage reappliquer_effacements [--fichier CHEMIN]
"""

from django.core.management.base import BaseCommand, CommandError

from core.services import effacements


class Command(BaseCommand):
    help = "Refait les anonymisations de la liste gardée hors de la base (après une restauration)."

    def add_arguments(self, parser):
        parser.add_argument("--fichier", help="Liste à relire (par défaut : celle du serveur).")

    def handle(self, *args, **options):
        chemin = options.get("fichier") or effacements.fichier()
        try:
            identifiants = effacements.lire(chemin)
        except OSError as erreur:
            raise CommandError(f"Liste des effacements illisible ({chemin}) : {erreur}") from erreur
        refaites = effacements.rejouer(chemin)
        self.stdout.write(
            f"Liste des effacements ({chemin}) : {len(identifiants)} fiche(s) notée(s), "
            f"{refaites} anonymisée(s) de nouveau."
        )
