"""Export complet des données dans un format ouvert : une archive ZIP, un fichier CSV par table métier.

Réservée à root : elle se lance par la commande du serveur seniors-manage, qui l'exige, et écrit sur sa sortie,
que root dirige vers un fichier à lui (l'utilisateur du service n'écrit rien sur le disque) :

    (umask 077; seniors-manage exporter_tout > /root/seniors-export-$(date +%Y%m%d).zip)
"""

import sys

from django.core.management.base import BaseCommand, CommandError

from core.services import export_complet


class Command(BaseCommand):
    help = (
        "Exporte toutes les données de l'application (un fichier CSV par table, UTF-8, en-têtes en français) dans "
        "une archive ZIP écrite sur la sortie : seniors-manage exporter_tout > /root/seniors-export.zip"
    )

    def handle(self, *args, **options):
        sortie = self.stdout._out
        if sortie.isatty():
            raise CommandError(
                "Diriger la sortie vers un fichier : "
                "(umask 077; seniors-manage exporter_tout > /root/seniors-export-$(date +%Y%m%d).zip)"
            )
        flux = getattr(sortie, "buffer", sortie)
        bilan = export_complet.ecrire_archive(flux)
        flux.flush()
        lignes = sum(bilan.values())
        sys.stderr.write(f"Export complet : {len(bilan)} fichiers, {lignes} ligne(s) au total.\n")
