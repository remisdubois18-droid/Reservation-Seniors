"""Prépare les rappels dus, les e-mails créés par l'administration (avant ou après les séances) et les liens
« mot de passe oublié » demandés, puis envoie les e-mails en file (timer systemd seniors-emails, chaque minute).

Un e-mail abandonné après toutes ses tentatives est inscrit au journal (Administration → journal, type « E-mails
et contacts ») et la commande se termine en erreur : l'unité seniors-emails.service apparaît « failed » dans la
supervision.

Une seule exécution à la fois : si le passage précédent n'est pas fini (serveur de messagerie lent), le suivant ne
fait rien, pour ne jamais préparer ni envoyer deux fois le même e-mail.
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from core import verrous
from core.models.parametres import parametres_en_memoire
from core.services import emails_automatiques
from core.services.emails import envoyer_file, preparer_rappels
from core.services.emails_agents import traiter_demandes

logger = logging.getLogger("seniors.emails")


class Command(BaseCommand):
    help = "Prépare les rappels avant les séances et envoie les e-mails en attente (avec nouvelles tentatives)."

    def handle(self, *args, **options):
        with verrous.tache_exclusive("envoyer_emails") as obtenu:
            if not obtenu:
                self.stdout.write("L'envoi des e-mails tourne déjà : rien à faire cette fois-ci.")
                return
            with parametres_en_memoire():
                self.envoyer()

    def envoyer(self):
        # Une erreur en préparant les rappels n'empêche pas d'envoyer les autres e-mails ; elle fait échouer la
        # commande ensuite (visible dans la supervision).
        erreur_rappels = None
        try:
            rappels = preparer_rappels()
        except Exception as erreur:  # noqa: BLE001
            logger.exception("Préparation des rappels impossible")
            erreur_rappels, rappels = erreur, 0
        if rappels:
            self.stdout.write(f"{rappels} rappel(s) avant séance préparé(s).")
        erreur_automatiques = None
        try:
            automatiques = emails_automatiques.preparer()
        except Exception as erreur:  # noqa: BLE001
            logger.exception("Préparation des e-mails créés par l'administration impossible")
            erreur_automatiques, automatiques = erreur, 0
        if automatiques:
            self.stdout.write(f"{automatiques} e-mail(s) avant ou après séance préparé(s).")
        # « Mot de passe oublié » : demandes de la page traitées ici (compte, limites, mise en file).
        erreur_liens = None
        try:
            liens = traiter_demandes()
        except Exception as erreur:  # noqa: BLE001
            logger.exception("Demandes « mot de passe oublié » non traitées")
            erreur_liens, liens = erreur, 0
        if liens:
            self.stdout.write(f"{liens} lien(s) « mot de passe oublié » mis en file.")
        envoyes, echecs, abandons = envoyer_file()
        if envoyes or echecs:
            self.stdout.write(f"{envoyes} e-mail(s) envoyé(s), {echecs} échec(s).")
        if abandons:
            raise CommandError(f"{abandons} e-mail(s) abandonné(s) après toutes les tentatives (voir le journal).")
        if erreur_liens is not None:
            raise CommandError(f"Demandes « mot de passe oublié » non traitées : {type(erreur_liens).__name__}.")
        if erreur_rappels is not None:
            raise CommandError(f"Rappels avant séance non préparés : {type(erreur_rappels).__name__}.")
        if erreur_automatiques is not None:
            raise CommandError(
                f"E-mails avant ou après séance non préparés : {type(erreur_automatiques).__name__}."
            )
