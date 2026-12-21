"""Vérifie que la clé du serveur (SENIORS_TOTP_KEY, dans /etc/seniors/seniors.env) lit les secrets de double
authentification enregistrés dans la base. Lancée par scripts/restore.sh après une restauration : la clé n'est pas
dans la copie de la base ; avec une autre clé, la restauration « réussit » et le site répond, mais aucun agent
concerné ne peut plus entrer son code.

    seniors-manage verifier_cle

Code de sortie 0 si tous les secrets se lisent (ou s'il n'y en a aucun), 1 sinon. Ne modifie rien.
"""

from django.core.management.base import BaseCommand, CommandError

from core.chiffrement import Illisible
from core.models import Agent


class Command(BaseCommand):
    help = "Vérifie que la clé du serveur lit les secrets de double authentification de la base."

    def handle(self, *args, **options):
        total = illisibles = 0
        for agent in Agent.objects.exclude(totp_secret="").only("pk", "totp_secret").iterator():
            total += 1
            if isinstance(agent.totp_secret, Illisible):
                illisibles += 1
        if illisibles:
            raise CommandError(
                f"Clé du serveur : {illisibles} secret(s) de double authentification sur {total} illisible(s). "
                "SENIORS_TOTP_KEY n'est pas la clé de cette base : remettez la clé d'origine dans "
                "/etc/seniors/seniors.env (copie hors du serveur : fichier seniors-cles-…), puis redémarrez "
                "l'application. Sinon, les agents concernés ne peuvent plus entrer leur code."
            )
        self.stdout.write(f"Clé du serveur : {total} secret(s) de double authentification lisible(s).")
