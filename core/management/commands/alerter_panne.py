"""Alerte de panne (EXP-01) : lancée par systemd (unité seniors-alerte@<unité>.service, OnFailure= des unités de
l'application) ou par le contrôle de la nuit (« etat »). Écrit l'alerte dans le journal du système et l'envoie par
e-mail aux adresses réglées dans « Régler les paramètres » (core/services/alertes.py).

    systemctl start seniors-alerte@seniors-emails.service   (essai comme une vraie panne : journal et e-mail)
"""

import os
import re

from django.core.management.base import BaseCommand, CommandError

from core.services import alertes

_PRIORITE = re.compile(r"^<\d>")


class Command(BaseCommand):
    help = "Écrit une alerte de panne dans le journal du système et l'envoie par e-mail."

    def add_arguments(self, parser):
        parser.add_argument("unite", help="Unité en panne (seniors, seniors-emails, seniors-quotidien, "
                                          "seniors-sauvegarde) ou « etat » (contrôle de la nuit).")
        parser.add_argument("--dossier-etat", default=str(alertes.DOSSIER_ETAT), help="Dossier de l'état de la nuit.")

    def handle(self, *args, **options):
        # Sortie vers le journal du système (unité seniors-alerte@) : « <2> » en tête de ligne donne la priorité du
        # message ; vers un écran (seniors-manage), il est ôté.
        sous_systemd = bool(os.environ.get("JOURNAL_STREAM"))

        def ecrire(ligne):
            self.stderr.write(ligne if sous_systemd else _PRIORITE.sub("", ligne))

        nom = options["unite"].removesuffix(".service")
        if not alertes.alerter(nom, dossier_etat=options["dossier_etat"], dossier_reperes=alertes.reperes_systemd(),
                               ecrire=ecrire):
            raise CommandError("Alerte écrite dans le journal du système, mais pas envoyée par e-mail.")
