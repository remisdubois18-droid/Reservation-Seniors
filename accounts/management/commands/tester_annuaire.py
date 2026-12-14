"""Contrôle pas à pas de la connexion à l'annuaire de la collectivité (LDAP / Active Directory).

    sudo seniors-manage tester_annuaire [prenom.nom@ville.fr]

Lit les réglages SENIORS_LDAP_* comme l'application, sans rien modifier : connexion chiffrée et certificat (ou liaison
en clair, signalée « [ATTENTION] », avec SENIORS_LDAP_TLS=non), compte de service, endroit où chercher, groupe, nombre
de comptes qui peuvent être rattachés et, si elle est donnée, l'adresse d'un agent. Aucun mot de passe n'est affiché.
Code de sortie 1 au premier échec (utilisé par deploy/install.sh et scripts/verifier-installation.sh).
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from accounts import directory


class Command(BaseCommand):
    help = "Teste la connexion à l'annuaire de la collectivité avec les réglages de /etc/seniors/seniors.env."

    def add_arguments(self, parser):
        parser.add_argument("adresse", nargs="?", default="", help="adresse d'un agent à retrouver (facultatif)")

    def handle(self, *args, adresse="", **options):
        if not settings.SENIORS_LDAP_URI:
            self.stdout.write("Connexion par l'annuaire non réglée (SENIORS_LDAP_URI vide) : rien à tester.")
            return
        echecs = 0
        for etape in directory.diagnostic(adresse):
            if etape.reussi and etape.avertissement:
                self.stdout.write(f"[ATTENTION] {etape.libelle}")
                if etape.conseil:
                    self.stdout.write(f"         → {etape.conseil}")
                continue
            if etape.reussi:
                self.stdout.write(f"[OK]     {etape.libelle}")
                continue
            echecs += 1
            self.stdout.write(f"[ÉCHEC]  {etape.libelle}")
            if etape.conseil:
                self.stdout.write(f"         → {etape.conseil}")
        if echecs:
            raise SystemExit(1)
        self.stdout.write("Connexion par l'annuaire prête : l'administrateur peut rattacher les comptes des agents.")
