"""Affiche un nouveau lien pour choisir le mot de passe d'un compte (lien d'installation perdu ou expiré)."""

from django.core.management.base import BaseCommand, CommandError

from accounts import activation
from core import journal
from core.journal import C
from core.models import Agent
from core.services.emails_agents import lien_mot_de_passe


class Command(BaseCommand):
    help = "Lien (3 jours) pour choisir le mot de passe d'un compte. Sans --email : liste les comptes."

    def add_arguments(self, parser):
        parser.add_argument("--email", help="Adresse du compte")

    def handle(self, *args, **options):
        if not options["email"]:
            self.stdout.write("Comptes actifs (relancer avec --email ADRESSE) :")
            for agent in Agent.objects.filter(is_active=True).order_by("nom_complet"):
                self.stdout.write(f"  {agent.email}  ({agent.nom_complet})")
            return
        agent = Agent.objects.filter(email__iexact=options["email"].strip(), is_active=True).first()
        if agent is None:
            raise CommandError("Aucun compte actif avec cette adresse.")
        journal.noter(None, C.COMPTE, "lien_mot_de_passe", "Lien de mot de passe affiché (serveur)", cible_agent=agent)
        if not agent.a_double_authentification:
            # Double authentification pas encore activée : elle pourra l'être dans les 3 jours, dans le navigateur
            # qui ouvre ce lien (accounts/activation.py).
            activation.ouvrir(agent)
        self.stdout.write("Lien pour choisir le mot de passe (valable 3 jours, utilisable une fois) :")
        self.stdout.write(lien_mot_de_passe(agent))
