"""Tâches quotidiennes (timer systemd seniors-quotidien, chaque nuit) :
- vider les listes d'attente des séances passées (RG-17) ;
- rappel du renouvellement par e-mail (UTI-01), à la date réglée, une fois par an, par la file d'envoi ;
- bascule annuelle au 1er janvier (RG-26), rattrapée si le serveur était arrêté ;
- durées de conservation des données (RG-27 : 24 mois par défaut pour les participants).
"""

from django.core.management.base import BaseCommand

from core.services import annee, conservation, inscriptions


class Command(BaseCommand):
    help = ("Tâches quotidiennes : listes d'attente des séances passées, rappel du renouvellement, bascule annuelle, "
            "conservation.")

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
