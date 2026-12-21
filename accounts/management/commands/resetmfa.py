"""Réinitialise la double authentification d'un agent (téléphone perdu et plus de code de secours) : ses sessions
sont fermées, il reçoit un avertissement et le lien d'activation (3 jours), aussi affiché ici."""

from django.core.management.base import BaseCommand, CommandError

from accounts import activation
from accounts.services import reinitialiser_double_authentification
from core.models import Agent


class Command(BaseCommand):
    help = ("Réinitialise la double authentification d'un agent : il la réactivera avec le lien reçu par e-mail "
            "(3 jours).")

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        agent = Agent.objects.filter(email__iexact=options["email"]).first()
        if agent is None:
            raise CommandError("Aucun compte avec cette adresse.")
        reinitialiser_double_authentification(agent)
        self.stdout.write(self.style.SUCCESS("Double authentification réinitialisée, sessions fermées."))
        self.stdout.write("Lien d'activation (valable 3 jours, une seule fois), aussi envoyé par e-mail :")
        self.stdout.write(activation.lien(agent))
