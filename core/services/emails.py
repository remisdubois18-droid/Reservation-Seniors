"""E-mails aux participants (section 11) : file d'envoi avec nouvelles tentatives, liste « À contacter ».

- Les textes sont modifiables dans l'administration (ModeleEmail). Seuls les repères de la liste REPERES sont
  remplacés (« {prenom} », « {activite} »…) : aucun code n'est exécuté, rien d'autre n'est lisible.
- L'adresse générique du service (paramètre) est mise en copie.
- Une personne sans e-mail concernée par un message est ajoutée à la liste « À contacter » (RG-20).
- L'envoi réel est fait par la commande `envoyer_emails` (timer systemd chaque minute).
"""

import datetime as dt
import logging
import re

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import AContacter, EmailEnFile, ModeleEmail, Parametres

logger = logging.getLogger("seniors.emails")

REPERES = ("prenom", "nom", "activite", "date", "heure", "heure_fin", "lieu", "service", "changements", "motif")
_REPERE = re.compile(r"\{(\w+)\}")
# Délais avant chaque nouvelle tentative (minutes) ; au-delà, l'e-mail est marqué en échec définitif.
DELAIS_MINUTES = (5, 15, 60, 180, 720)

RAISON_DU_CODE = {
    ModeleEmail.Code.INSCRIT_DEPUIS_ATTENTE: AContacter.Raison.INSCRIT_DEPUIS_ATTENTE,
    ModeleEmail.Code.SEANCE_MODIFIEE: AContacter.Raison.SEANCE_MODIFIEE,
    ModeleEmail.Code.SEANCE_ANNULEE: AContacter.Raison.SEANCE_ANNULEE,
}


def remplacer(texte, valeurs):
    return _REPERE.sub(lambda m: str(valeurs[m.group(1)]) if m.group(1) in valeurs else m.group(0), texte)


def valeurs(participant, seance, **extra):
    parametres = Parametres.charger()
    donnees = {
        "prenom": participant.prenom,
        "nom": participant.nom,
        "activite": seance.activite.nom,
        "date": timeutils.date_longue(seance.date),
        "heure": timeutils.heure_courte(seance.heure_debut),
        "heure_fin": timeutils.heure_courte(seance.heure_fin),
        "lieu": str(seance.lieu) if seance.lieu else "lieu à confirmer",
        "service": parametres.nom_service,
        "changements": "",
        "motif": "",
    }
    donnees.update({k: v for k, v in extra.items() if k in REPERES})
    return donnees


def prevenir(participant, seance, code, detail="", **extra):
    """Met un e-mail en file, ou ajoute la personne à la liste « À contacter » si elle n'a pas d'e-mail."""
    if participant.email:
        modele = ModeleEmail.objects.get(code=code)
        donnees = valeurs(participant, seance, **extra)
        return EmailEnFile.objects.create(
            code=code,
            destinataire=participant.email,
            copie=Parametres.charger().adresse_service,
            sujet=remplacer(modele.sujet, donnees)[:250],
            corps=remplacer(modele.corps, donnees),
            participant=participant,
            prochaine_tentative=timeutils.now(),
        )
    return AContacter.objects.create(
        participant=participant, seance=seance, raison=RAISON_DU_CODE[code], detail=detail[:250]
    )


def envoyer_file(limite=100):
    """Envoie les e-mails dus. Renvoie (envoyés, échecs de cette passe, abandons définitifs de cette passe)."""
    envoyes = echecs = abandons = 0
    maintenant = timeutils.now()
    a_traiter = list(
        EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER, prochaine_tentative__lte=maintenant)
        .order_by("prochaine_tentative")
        .values_list("pk", flat=True)[:limite]
    )
    for pk in a_traiter:
        with transaction.atomic():
            message = EmailEnFile.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
            if message is None or message.statut != EmailEnFile.Statut.A_ENVOYER:
                continue
            courriel = EmailMessage(
                subject=message.sujet,
                body=message.corps,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[message.destinataire],
                cc=[message.copie] if message.copie else [],
            )
            message.tentatives += 1
            try:
                courriel.send(fail_silently=False)
            except Exception as erreur:  # noqa: BLE001 — serveur de messagerie indisponible, refus…
                echecs += 1
                message.derniere_erreur = type(erreur).__name__[:250]
                if message.tentatives > len(DELAIS_MINUTES):
                    message.statut = EmailEnFile.Statut.ECHEC
                    abandons += 1
                    logger.warning("E-mail %s abandonné après %s tentatives", message.uuid, message.tentatives)
                    journal.noter(None, C.EMAIL, "email_abandonne",
                                  f"E-mail abandonné après {message.tentatives} tentatives "
                                  f"({message.code or 'e-mail'}) : prévenir la personne par téléphone",
                                  participant=message.participant)
                else:
                    delai = DELAIS_MINUTES[message.tentatives - 1]
                    message.prochaine_tentative = timeutils.now() + dt.timedelta(minutes=delai)
            else:
                envoyes += 1
                message.statut = EmailEnFile.Statut.ENVOYE
                message.envoye_le = timeutils.now()
                message.derniere_erreur = ""
            message.save()
    return envoyes, echecs, abandons
