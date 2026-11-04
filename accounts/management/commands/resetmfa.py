"""Réinitialise la double authentification d'un agent (téléphone perdu et plus de code de secours)."""

from django.core.management.base import BaseCommand, CommandError

from accounts.services import reinitialiser_double_authentification
from core.models import Agent


class Command(BaseCommand):
    help = "Réinitialise la double authentification d'un agent : il la réactivera à sa prochaine connexion."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        agent = Agent.objects.filter(email__iexact=options["email"]).first()
        if agent is None:
            raise CommandError("Aucun compte avec cette adresse.")
        reinitialiser_double_authentification(agent)
        self.stdout.write(self.style.SUCCESS("Double authentification réinitialisée."))
