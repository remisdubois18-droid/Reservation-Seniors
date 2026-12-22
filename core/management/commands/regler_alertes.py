"""Règle les adresses qui reçoivent les alertes (question « Adresse qui reçoit les alertes » de deploy/install.sh,
deploy/regler-messagerie.sh et deploy/upgrade.sh).

    seniors-manage regler_alertes dsi@ville.fr                 (plusieurs : séparées par des virgules)
    seniors-manage regler_alertes aucun                        (plus d'adresse)
    seniors-manage regler_alertes --si-vide dsi@ville.fr       (ne remplace jamais un réglage déjà fait)

Une seule réponse pour les deux réglages de l'administration : alertes de panne (« Régler les paramètres », plusieurs
adresses) et alertes de sécurité (« Sécurité des connexions », une adresse : la première de la liste). Une adresse de
sécurité réglée à part, différente de celles des pannes, n'est jamais changée ; redonner les mêmes adresses de panne ne
change rien (sécurité vide = tous les administrateurs)."""

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import journal
from core.journal import C
from core.models import Parametres
from core.models.parametres import liste_adresses


class Command(BaseCommand):
    help = "Règle les adresses qui reçoivent les alertes de panne et de sécurité."

    def add_arguments(self, parser):
        parser.add_argument("adresses", help="Adresses séparées par des virgules, ou « aucun »")
        parser.add_argument("--si-vide", action="store_true", help="Ne remplace pas un réglage déjà fait")

    @transaction.atomic
    def handle(self, *args, **options):
        texte = options["adresses"].strip()
        adresses = [] if texte.lower() == "aucun" else liste_adresses(texte)
        reglages = Parametres.charger()
        avant = [a.lower() for a in liste_adresses(reglages.adresses_alertes)]
        securite = reglages.alerte_securite_email
        apres = [a.lower() for a in adresses]
        nouvelles = {}
        if apres != avant and not (options["si_vide"] and (avant or securite)):
            nouvelles["adresses_alertes"] = ", ".join(adresses)
            # Sécurité : première réponse, ou adresse qui suivait celles des pannes et n'y est plus.
            if (not avant and not securite) or (securite.lower() in avant and securite.lower() not in apres):
                nouvelles["alerte_securite_email"] = adresses[0] if adresses else ""
        changes = {champ: valeur for champ, valeur in nouvelles.items() if getattr(reglages, champ) != valeur}
        for champ, valeur in changes.items():
            try:
                setattr(reglages, champ, Parametres._meta.get_field(champ).clean(valeur, reglages))
            except ValidationError as erreur:
                raise CommandError(" ".join(erreur.messages)) from None
        if changes:
            reglages.save(update_fields=[*changes, "modifie_le"])
            journal.noter(None, C.PARAMETRES, "parametres_modifies",
                          "Paramètres modifiés (adresses des alertes, réglées sur le serveur)", details=changes)
        self.stdout.write(f"Alertes de panne : {reglages.adresses_alertes or 'aucune adresse'} ; "
                          f"alertes de sécurité : {reglages.alerte_securite_email or 'tous les administrateurs'}.")
