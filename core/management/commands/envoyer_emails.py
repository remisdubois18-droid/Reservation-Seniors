"""Envoie les e-mails en file (timer systemd seniors-emails, chaque minute)."""

from django.core.management.base import BaseCommand

from core.services.emails import envoyer_file


class Command(BaseCommand):
    help = "Envoie les e-mails en attente (avec nouvelles tentatives en cas d'échec)."

    def handle(self, *args, **options):
        envoyes, echecs = envoyer_file()
        if envoyes or echecs:
            self.stdout.write(f"{envoyes} e-mail(s) envoyé(s), {echecs} échec(s).")
