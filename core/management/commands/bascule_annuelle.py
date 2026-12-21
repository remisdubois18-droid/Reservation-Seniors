"""Bascule annuelle (RG-26), à la demande (normalement lancée par taches_quotidiennes au 1er janvier)."""

from django.core.management.base import BaseCommand, CommandError

from core.services import annee


class Command(BaseCommand):
    help = "Désactive les fiches non renouvelées pour l'année en cours et annule leurs inscriptions futures."

    def add_arguments(self, parser):
        parser.add_argument("--forcer", action="store_true", help="Relance même si l'année est déjà basculée.")

    def handle(self, *args, **options):
        try:
            rapport = annee.bascule_annuelle(forcer=options["forcer"])
        except annee.BasculeEnCours as erreur:
            raise CommandError("La bascule annuelle tourne déjà : rien n'a été fait.") from erreur
        self.stdout.write(str(rapport) if rapport else "Déjà fait pour cette année : rien à faire.")
        if rapport and rapport.get("fiches_en_erreur"):
            raise CommandError(f"{rapport['fiches_en_erreur']} fiche(s) en erreur (voir le journal technique).")
