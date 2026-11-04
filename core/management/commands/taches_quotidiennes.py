"""Tâches quotidiennes (timer systemd seniors-quotidien, chaque nuit) :
- vider les listes d'attente des séances passées (RG-17) ;
- bascule annuelle au 1er janvier (RG-26), rattrapée si le serveur était arrêté ;
- suppression / anonymisation selon les durées de conservation (RG-27), inactive tant qu'elles ne sont pas réglées.
"""

from django.core.management.base import BaseCommand

from core.services import annee, inscriptions


class Command(BaseCommand):
    help = "Tâches quotidiennes : listes d'attente des séances passées, bascule annuelle, conservation."

    def handle(self, *args, **options):
        videes = inscriptions.cloturer_seances_passees()
        self.stdout.write(f"Listes d'attente : {videes} inscription(s) retirée(s) des séances passées.")
        if annee.premiere_execution_marquee():
            self.stdout.write("Première exécution : l'année en cours est notée comme déjà basculée.")
        elif annee.bascule_due():
            rapport = annee.bascule_annuelle()
            self.stdout.write(f"Bascule annuelle : {rapport}")
        rapport = annee.purger()
        if rapport["actif"]:
            self.stdout.write(f"Conservation : {rapport}")
        else:
            self.stdout.write("Conservation : durées non réglées, rien n'est supprimé (RG-27).")
