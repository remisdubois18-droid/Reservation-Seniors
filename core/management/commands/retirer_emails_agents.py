"""Avant un retour à une version d'avant 1.5.2 (deploy/rollback.sh) : les e-mails aux collègues encore en file sont
marqués « plus utiles », et les demandes « mot de passe oublié » en attente effacées.

L'ancienne version ne saurait pas les envoyer correctement : elle ne fabrique pas le lien au moment de l'envoi, ni ne
vérifie que le compte est toujours actif. Les collègues concernés refont leur demande, ou un administrateur utilise
« Renvoyer le lien d'accès ».
"""

from django.core.management.base import BaseCommand

from core.models import DemandeMotDePasse, EmailEnFile
from core.services import emails_agents


class Command(BaseCommand):
    help = "Retire de la file les e-mails aux collègues (avant un retour à une version d'avant 1.5.2)."

    def handle(self, *args, **options):
        retires = EmailEnFile.objects.filter(code__in=list(emails_agents.GENRES),
                                             statut=EmailEnFile.Statut.A_ENVOYER).update(
            statut=EmailEnFile.Statut.INUTILE)
        demandes, _ = DemandeMotDePasse.objects.all().delete()
        self.stdout.write(f"{retires} e-mail(s) aux collègues retiré(s) de la file, {demandes} demande(s) effacée(s).")
