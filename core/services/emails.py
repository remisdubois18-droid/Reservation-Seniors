"""E-mails aux participants (section 11) : file d'envoi avec nouvelles tentatives, liste « À contacter ».

- Les textes et les réglages (envoyé ou non, copie au service, délai du rappel) se changent dans l'administration
  (ModeleEmail). Seuls les repères de la liste REPERES sont remplacés (« {prenom} », « {activite} »…) : aucun code
  n'est exécuté, rien d'autre n'est lisible.
- E-mails d'information (passage depuis la liste d'attente, séance modifiée ou annulée) : une personne sans e-mail,
  ou un e-mail désactivé, l'ajoute à la liste « À contacter » (RG-20) — elle est toujours prévenue.
- E-mails de service (confirmation d'inscription, rappel avant la séance) : envoyés seulement s'ils sont activés et
  si la personne a une adresse ; ils contiennent son lien personnel d'annulation (`core/services/annulation.py`).
- L'envoi réel est fait par la commande `envoyer_emails` (timer systemd chaque minute), qui prépare aussi les
  rappels dus.
"""

import datetime as dt
import logging
import re
import secrets

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.urls import reverse

from core import journal, timeutils
from core.journal import C
from core.models import AContacter, EmailEnFile, Inscription, ModeleEmail, Parametres, Participant, Seance

logger = logging.getLogger("seniors.emails")

Code = ModeleEmail.Code

REPERES = (
    "prenom", "nom", "activite", "date", "heure", "heure_fin", "lieu", "service", "changements", "motif", "seances",
    "annulation",
)
AIDE_REPERES = {
    "prenom": "prénom de la personne",
    "nom": "nom de la personne",
    "activite": "nom de l’activité",
    "date": "date de la séance (« mardi 10 novembre »)",
    "heure": "heure de début",
    "heure_fin": "heure de fin",
    "lieu": "lieu de la séance",
    "service": "nom du service",
    "changements": "ce qui a changé (modification de séance)",
    "motif": "motif de l’annulation",
    "seances": "liste des séances de l’inscription (une ligne par séance)",
    "annulation": "phrase avec le lien personnel pour annuler sa venue, sans compte",
}
_REPERE = re.compile(r"\{(\w+)\}")
# Délais avant chaque nouvelle tentative (minutes) ; au-delà, l'e-mail est marqué en échec définitif.
DELAIS_MINUTES = (5, 15, 60, 180, 720)
DELAI_RAPPEL_PAR_DEFAUT = 24

# Ordre d'affichage dans l'administration et moment de l'envoi.
ORDRE = (
    Code.INSCRIPTION_CONFIRMEE, Code.RAPPEL_SEANCE, Code.INSCRIT_DEPUIS_ATTENTE, Code.SEANCE_MODIFIEE,
    Code.SEANCE_ANNULEE,
)
QUAND = {
    Code.INSCRIPTION_CONFIRMEE: "Quand un agent inscrit la personne (un seul e-mail pour une inscription chaque "
    "semaine) ou confirme une inscription « à confirmer ».",
    Code.RAPPEL_SEANCE: "Avant chaque séance où la personne est inscrite.",
    Code.INSCRIT_DEPUIS_ATTENTE: "Quand une place se libère et que la personne passe de la liste d’attente aux "
    "inscrits.",
    Code.SEANCE_MODIFIEE: "Quand l’horaire, le lieu ou l’intervenant d’une séance change.",
    Code.SEANCE_ANNULEE: "Quand une séance est annulée.",
}

RAISON_DU_CODE = {
    Code.INSCRIT_DEPUIS_ATTENTE: AContacter.Raison.INSCRIT_DEPUIS_ATTENTE,
    Code.SEANCE_MODIFIEE: AContacter.Raison.SEANCE_MODIFIEE,
    Code.SEANCE_ANNULEE: AContacter.Raison.SEANCE_ANNULEE,
}
# Messages d'information : la personne doit être prévenue, par e-mail ou à défaut par téléphone (RG-19, RG-20).
INFORMATION = tuple(RAISON_DU_CODE)


def remplacer(texte, valeurs):
    return _REPERE.sub(lambda m: str(valeurs[m.group(1)]) if m.group(1) in valeurs else m.group(0), texte)


# --- Lien personnel d'annulation -----------------------------------------------------------------------------


def jeton_annulation(participant):
    """Jeton du lien personnel (256 bits aléatoires), créé au premier besoin et gardé tant que la fiche existe."""
    if not participant.jeton_annulation:
        Participant.objects.filter(pk=participant.pk, jeton_annulation__isnull=True).update(
            jeton_annulation=secrets.token_urlsafe(32)
        )
        participant.jeton_annulation = Participant.objects.values_list("jeton_annulation", flat=True).get(
            pk=participant.pk
        )
    return participant.jeton_annulation


def lien_annulation(participant):
    return settings.SENIORS_SITE_URL + reverse("annulation:page", args=[jeton_annulation(participant)])


def phrase_annulation(participant, parametres):
    if parametres.annulation_par_lien and participant.actif:
        return (
            "Vous ne pourrez pas venir ? Prévenez-nous avec votre lien personnel, sans compte ni mot de passe :\n"
            f"{lien_annulation(participant)}\nVotre place pourra être proposée à une autre personne."
        )
    return f"Vous ne pourrez pas venir ? Merci de prévenir le {parametres.nom_service} au plus vite."


# --- Préparation des messages ------------------------------------------------------------------------------


def ligne_seance(seance, inscription=None):
    texte = (
        f"- {timeutils.date_longue(seance.date)} de {timeutils.heure_courte(seance.heure_debut)} à "
        f"{timeutils.heure_courte(seance.heure_fin)}, {seance.lieu if seance.lieu else 'lieu à confirmer'}"
    )
    if inscription is not None and inscription.statut == Inscription.Statut.EN_ATTENTE:
        texte += f" (liste d’attente, position {inscription.position} : vous serez prévenu(e) si une place se libère)"
    return texte


def valeurs(participant, seance, modele=None, **extra):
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
        "seances": ligne_seance(seance),
    }
    # Le lien n'est créé que si le texte l'utilise.
    if modele is None or "{annulation}" in modele.corps + modele.sujet:
        donnees["annulation"] = phrase_annulation(participant, parametres)
    donnees.update({k: v for k, v in extra.items() if k in REPERES})
    return donnees


def mettre_en_file(participant, seance, code, *, modele=None, **extra):
    """Met l'e-mail en file s'il est activé et si la personne a une adresse ; renvoie l'EmailEnFile ou None."""
    modele = modele or ModeleEmail.objects.get(code=code)
    if not participant.email or not modele.actif:
        return None
    donnees = valeurs(participant, seance, modele, **extra)
    return EmailEnFile.objects.create(
        code=code,
        destinataire=participant.email,
        copie=Parametres.charger().adresse_service if modele.copie_service else "",
        sujet=remplacer(modele.sujet, donnees)[:250],
        corps=remplacer(modele.corps, donnees),
        participant=participant,
        prochaine_tentative=timeutils.now(),
    )


def prevenir(participant, seance, code, detail="", **extra):
    """Message d'information : e-mail en file, ou personne ajoutée à « À contacter » (sans e-mail, ou e-mail
    désactivé dans l'administration)."""
    modele = ModeleEmail.objects.get(code=code)
    email = mettre_en_file(participant, seance, code, modele=modele, **extra)
    if email is not None:
        return email
    if participant.email:
        detail = f"{detail} (e-mail désactivé dans l’administration)" if detail else "E-mail désactivé"
    return AContacter.objects.create(
        participant=participant, seance=seance, raison=RAISON_DU_CODE[code], detail=detail[:250]
    )


# --- Confirmation d'inscription et rappel avant la séance ---------------------------------------------------


def delai_rappel(modele=None):
    modele = modele or ModeleEmail.objects.filter(code=Code.RAPPEL_SEANCE).first()
    return dt.timedelta(hours=(modele.delai_heures if modele and modele.delai_heures else DELAI_RAPPEL_PAR_DEFAUT))


def rappel_deja_du(inscriptions):
    """Inscriptions dont l'heure du rappel est passée : le message qui vient d'être envoyé en tient lieu."""
    maintenant = timeutils.now()
    delai = delai_rappel()
    pks = [
        i.pk for i in inscriptions if i.statut == Inscription.Statut.INSCRIT and i.seance.debut - delai <= maintenant
    ]
    if pks:
        Inscription.objects.filter(pk__in=pks, rappel_le__isnull=True).update(rappel_le=maintenant)


def confirmer_inscriptions(participant, inscriptions):
    """Un e-mail de confirmation pour une ou plusieurs inscriptions (série « chaque semaine »), si l'une au moins
    est « inscrit ». Les séances en liste d'attente de la série sont citées avec leur position."""
    inscrites = [i for i in inscriptions if i.statut == Inscription.Statut.INSCRIT]
    if not inscrites:
        return None
    citees = sorted(
        (i for i in inscriptions if i.statut in (Inscription.Statut.INSCRIT, Inscription.Statut.EN_ATTENTE)),
        key=lambda i: (i.seance.date, i.seance.heure_debut),
    )
    premiere = min(inscrites, key=lambda i: (i.seance.date, i.seance.heure_debut)).seance
    email = mettre_en_file(participant, premiere, Code.INSCRIPTION_CONFIRMEE,
                           seances="\n".join(ligne_seance(i.seance, i) for i in citees))
    if email is not None:
        rappel_deja_du(inscrites)
    return email


def preparer_rappels(limite=500):
    """Met en file les rappels dus : séances prévues qui commencent dans le délai réglé (24 h par défaut).

    Un rappel par inscription (champ `rappel_le`), seulement pour les inscrits qui ont une adresse e-mail ; une
    séance déjà commencée n'en reçoit plus. Renvoie le nombre de rappels mis en file.
    """
    modele = ModeleEmail.objects.filter(code=Code.RAPPEL_SEANCE).first()
    if modele is None or not modele.actif:
        return 0
    maintenant = timeutils.now()
    horizon = maintenant + delai_rappel(modele)
    candidates = (
        Inscription.objects.filter(
            statut=Inscription.Statut.INSCRIT,
            rappel_le__isnull=True,
            participant__actif=True,
            seance__statut=Seance.Statut.PREVUE,
            seance__date__gte=timeutils.today(),
            seance__date__lte=horizon.astimezone(timeutils.PARIS).date(),
        )
        .exclude(participant__email="")
        .select_related("participant", "seance__activite", "seance__lieu")
        .order_by("seance__date", "seance__heure_debut")
    )
    nombre = 0
    for inscription in candidates[:limite]:
        if not maintenant < inscription.seance.debut <= horizon:
            continue
        with transaction.atomic():
            verrou = (
                Inscription.objects.select_for_update(skip_locked=True)
                .filter(pk=inscription.pk, statut=Inscription.Statut.INSCRIT, rappel_le__isnull=True)
                .first()
            )
            if verrou is None:
                continue
            if mettre_en_file(inscription.participant, inscription.seance, Code.RAPPEL_SEANCE, modele=modele):
                nombre += 1
            Inscription.objects.filter(pk=inscription.pk).update(rappel_le=maintenant)
    return nombre


def oublier_rappels(seance):
    """Horaire de la séance changé : le rappel est refait s'il n'est pas encore dû."""
    if seance.debut - delai_rappel() > timeutils.now():
        seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).update(rappel_le=None)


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
