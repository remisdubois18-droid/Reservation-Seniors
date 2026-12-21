"""Tâches quotidiennes (timer systemd seniors-quotidien, chaque nuit) :
- vider les listes d'attente des séances passées (RG-17) ;
- rappel du renouvellement par e-mail (UTI-01), à la date réglée, une fois par an, par la file d'envoi ;
- bascule annuelle au 1er janvier (RG-26), rattrapée si le serveur était arrêté ;
- durées de conservation des données (RG-27 : 24 mois par défaut pour les participants ; journal, consultations,
  comptes et intervenants désactivés : durées renseignées par le délégué à la protection des données) ;
- sessions de connexion expirées supprimées de la base (clearsessions) ;
- liste des effacements gardée hors de la base complétée si besoin (core/services/effacements.py).
"""

import logging

from django.core.management import call_command
from django.core.management.base import BaseCommand

from core.services import annee, conservation, effacements, inscriptions

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = ("Tâches quotidiennes : listes d'attente des séances passées, rappel du renouvellement, bascule annuelle, "
            "conservation, sessions expirées, liste des effacements.")

    def handle(self, *args, **options):
        videes = inscriptions.cloturer_seances_passees()
        self.stdout.write(f"Listes d'attente : {videes} inscription(s) retirée(s) des séances passées.")
        if annee.premiere_execution_marquee():
            self.stdout.write("Première exécution : l'année en cours est notée comme déjà basculée.")
        elif annee.bascule_due():
            rapport = annee.bascule_annuelle()
            self.stdout.write(f"Bascule annuelle : {rapport}")
        rappels = annee.preparer_rappel_renouvellement()
        if rappels is not None:
            self.stdout.write(f"Rappel du renouvellement : {rappels} e-mail(s) mis en file.")
        self.stdout.write(conservation.resume(conservation.appliquer()))
        call_command("clearsessions")
        self.stdout.write("Sessions expirées supprimées.")
        try:
            ajoutes = effacements.rattraper()
        except OSError:
            logger.exception("Liste des effacements : écriture impossible dans %s.", effacements.fichier())
            self.stderr.write(f"Liste des effacements : écriture impossible dans {effacements.fichier()}.")
        else:
            if ajoutes:
                self.stdout.write(f"Liste des effacements : {ajoutes} fiche(s) anonymisée(s) ajoutée(s).")
