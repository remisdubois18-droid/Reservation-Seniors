"""Tâches quotidiennes (timer systemd seniors-quotidien, chaque nuit) :
- vider les listes d'attente des séances passées (RG-17) ;
- bascule annuelle au 1er janvier (RG-26), rattrapée si le serveur était arrêté ;
- rappel du renouvellement par e-mail (UTI-01), à la date réglée, une fois par an, par la file d'envoi ;
- durées de conservation des données (RG-27 : 24 mois par défaut pour les participants ; journal, consultations,
  comptes et intervenants désactivés : durées renseignées par le délégué à la protection des données) ;
- sessions de connexion expirées supprimées de la base (clearsessions) ;
- liste des effacements gardée hors de la base complétée si besoin (core/services/effacements.py).

Chaque étape est indépendante : une erreur dans l'une est écrite dans le journal technique (journalctl -u
seniors-quotidien), les suivantes sont faites quand même, puis la commande se termine en erreur pour que l'unité
seniors-quotidien.service apparaisse « failed » dans la supervision.

Une seule exécution à la fois : si la tâche tourne déjà (relance à la main pendant le passage de la nuit), la
seconde ne fait rien.
"""

import logging

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core import verrous
from core.models.parametres import parametres_en_memoire
from core.services import annee, conservation, effacements, inscriptions

logger = logging.getLogger("seniors.taches")


class Command(BaseCommand):
    help = ("Tâches quotidiennes : listes d'attente des séances passées, bascule annuelle, rappel du "
            "renouvellement, conservation, sessions expirées, liste des effacements.")

    def etapes(self):
        """(nom affiché en cas d'erreur, fonction) dans l'ordre d'exécution."""
        return [
            ("listes d'attente des séances passées", self.listes_attente),
            ("bascule annuelle", self.bascule),
            ("rappel du renouvellement", self.rappel_renouvellement),
            ("conservation des données", self.conservation),
            ("sessions expirées", self.sessions),
            ("liste des effacements", self.liste_des_effacements),
        ]

    def handle(self, *args, **options):
        with verrous.tache_exclusive("taches_quotidiennes") as obtenu:
            if not obtenu:
                self.stdout.write("Les tâches de la nuit tournent déjà : rien à faire cette fois-ci.")
                return
            en_erreur = []
            for nom, etape in self.etapes():
                try:
                    with parametres_en_memoire():
                        etape()
                except Exception:  # noqa: BLE001 - une étape en erreur n'empêche pas les suivantes
                    logger.exception("Tâches de la nuit : étape « %s » en erreur", nom)
                    en_erreur.append(nom)
        if en_erreur:
            raise CommandError("Étape(s) en erreur : " + ", ".join(en_erreur) + " (voir le journal technique).")

    def listes_attente(self):
        videes = inscriptions.cloturer_seances_passees()
        self.stdout.write(f"Listes d'attente : {videes} inscription(s) retirée(s) des séances passées.")

    def bascule(self):
        if annee.premiere_execution_marquee():
            self.stdout.write("Première exécution : l'année en cours est notée comme déjà basculée.")
        elif annee.bascule_due():
            rapport = annee.bascule_annuelle()
            self.stdout.write(f"Bascule annuelle : {rapport}")
            if rapport and rapport.get("fiches_en_erreur"):
                raise RuntimeError(f"{rapport['fiches_en_erreur']} fiche(s) en erreur pendant la bascule annuelle")

    def rappel_renouvellement(self):
        rappels = annee.preparer_rappel_renouvellement()
        if rappels is not None:
            self.stdout.write(f"Rappel du renouvellement : {rappels} e-mail(s) mis en file.")

    def conservation(self):
        self.stdout.write(conservation.resume(conservation.appliquer()))

    def sessions(self):
        call_command("clearsessions")
        self.stdout.write("Sessions expirées supprimées.")

    def liste_des_effacements(self):
        # Écriture impossible : l'étape est en erreur (supervision), l'anonymisation elle-même est faite.
        ajoutes = effacements.rattraper()
        if ajoutes:
            self.stdout.write(f"Liste des effacements : {ajoutes} fiche(s) anonymisée(s) ajoutée(s).")
