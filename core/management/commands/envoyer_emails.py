"""Prépare les rappels dus puis envoie les e-mails en file (timer systemd seniors-emails, chaque minute).

Un e-mail abandonné après toutes ses tentatives est inscrit au journal (Administration → journal, type « E-mails
et contacts ») et la commande se termine en erreur : l'unité seniors-emails.service apparaît « failed » dans la
supervision.
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from core.services.emails import envoyer_file, preparer_rappels

logger = logging.getLogger("seniors.emails")


class Command(BaseCommand):
    help = "Prépare les rappels avant les séances et envoie les e-mails en attente (avec nouvelles tentatives)."

    def handle(self, *args, **options):
        # Une erreur en préparant les rappels n'empêche pas d'envoyer les autres e-mails ; elle fait échouer la
        # commande ensuite (visible dans la supervision).
        erreur_rappels = None
        try:
            rappels = preparer_rappels()
        except Exception as erreur:  # noqa: BLE001
            logger.exception("Préparation des rappels impossible")
            erreur_rappels, rappels = erreur, 0
        if rappels:
            self.stdout.write(f"{rappels} rappel(s) avant séance préparé(s).")
        envoyes, echecs, abandons = envoyer_file()
        if envoyes or echecs:
            self.stdout.write(f"{envoyes} e-mail(s) envoyé(s), {echecs} échec(s).")
        if abandons:
            raise CommandError(f"{abandons} e-mail(s) abandonné(s) après toutes les tentatives (voir le journal).")
        if erreur_rappels is not None:
            raise CommandError(f"Rappels avant séance non préparés : {type(erreur_rappels).__name__}.")
