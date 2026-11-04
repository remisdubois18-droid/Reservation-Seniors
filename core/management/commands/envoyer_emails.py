"""Envoie les e-mails en file (timer systemd seniors-emails, chaque minute).

Un e-mail abandonné après toutes ses tentatives est inscrit au journal (Administration → journal, type « E-mails
et contacts ») et la commande se termine en erreur : l'unité seniors-emails.service apparaît « failed » dans la
supervision.
"""

from django.core.management.base import BaseCommand, CommandError

from core.services.emails import envoyer_file


class Command(BaseCommand):
    help = "Envoie les e-mails en attente (avec nouvelles tentatives en cas d'échec)."

    def handle(self, *args, **options):
        envoyes, echecs, abandons = envoyer_file()
        if envoyes or echecs:
            self.stdout.write(f"{envoyes} e-mail(s) envoyé(s), {echecs} échec(s).")
        if abandons:
            raise CommandError(f"{abandons} e-mail(s) abandonné(s) après toutes les tentatives (voir le journal).")
