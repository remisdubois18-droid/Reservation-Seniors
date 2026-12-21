"""Crée le premier compte administrateur (installation) et affiche le lien pour choisir son mot de passe."""

from django.core.management.base import BaseCommand, CommandError

from accounts import activation
from core import journal
from core.journal import C
from core.models import Agent, ModeleDroits
from core.services.emails_agents import envoyer_lien_mot_de_passe, lien_mot_de_passe


class Command(BaseCommand):
    help = "Crée un compte administrateur (local, double authentification à la première connexion)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--nom", required=True, help="Nom complet")
        parser.add_argument("--sans-email", action="store_true", help="N'envoie pas l'e-mail d'invitation")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        if Agent.objects.filter(email__iexact=email).exists():
            raise CommandError("Un compte existe déjà avec cette adresse.")
        agent = Agent(email=email, nom_complet=options["nom"].strip())
        agent.appliquer_modele(ModeleDroits.objects.get(code="administrateur"))
        agent.set_unusable_password()
        agent.save()
        journal.noter(None, C.COMPTE, "compte_cree", "Compte administrateur créé (installation)", cible_agent=agent)
        # Le lien ci-dessous (e-mail ou écran du serveur) prouve l'accès à la boîte : la double authentification
        # pourra être activée dans les 3 jours, dans le navigateur qui l'ouvre (accounts/activation.py).
        activation.ouvrir(agent)
        if not options["sans_email"]:
            # Mis en file : il part dans la minute (minuterie seniors-emails), avec nouvelles tentatives.
            envoyer_lien_mot_de_passe(agent, invitation=True)
            self.stdout.write("E-mail d'invitation mis en file d'envoi : il part dans la minute. S'il n'arrive pas, "
                              "donnez le lien ci-dessous à la personne.")
        self.stdout.write(self.style.SUCCESS(f"Compte créé : {agent.email}"))
        self.stdout.write("Lien pour choisir le mot de passe (valable 3 jours) :")
        self.stdout.write(lien_mot_de_passe(agent))
