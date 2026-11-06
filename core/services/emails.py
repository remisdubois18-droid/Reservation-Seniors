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
from django.db.models import Q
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
DELAI_RAPPEL_PAR_DEFAUT = 48  # deux jours avant : une annulation après le rappel n'est pas tardive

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


def objet(texte, valeurs):
    """Objet de l'e-mail sur une seule ligne (un repère sur plusieurs lignes, comme {seances}, le ferait refuser par
    le serveur de messagerie à chaque essai)."""
    return " ".join(remplacer(texte, valeurs).split())[:250]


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


def lien_actif(participant, parametres):
    return parametres.annulation_par_lien and participant.actif


def phrase_annulation(participant, parametres):
    if lien_actif(participant, parametres):
        return (
            "Vous ne pourrez pas venir ? Prévenez-nous avec votre lien personnel, sans compte ni mot de passe :\n"
            f"{lien_annulation(participant)}\nVotre place pourra être proposée à une autre personne."
        )
    return f"Vous ne pourrez pas venir ? Merci de prévenir le {parametres.nom_service} au plus vite."


# La copie au service ne reproduit pas le lien personnel : quiconque lit la boîte du service pourrait sinon annuler
# la venue de la personne en son nom.
PHRASE_COPIE = "[Copie pour le service : la personne a reçu son lien personnel d’annulation, non reproduit ici.]"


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
    """Met l'e-mail en file s'il est activé et si la personne a une adresse ; renvoie l'EmailEnFile ou None.

    Copie au service : dans le même message, sauf si le texte contient le lien personnel d'annulation ; la copie
    part alors à part, sans le lien.
    """
    modele = modele or ModeleEmail.objects.get(code=code)
    if not participant.email or not modele.actif:
        return None
    parametres = Parametres.charger()
    donnees = valeurs(participant, seance, modele, **extra)
    copie = parametres.adresse_service if modele.copie_service else ""
    avec_lien = "annulation" in donnees and lien_actif(participant, parametres)
    commun = {"code": code, "participant": participant, "seance": seance, "prochaine_tentative": timeutils.now()}
    email = EmailEnFile.objects.create(
        destinataire=participant.email,
        copie="" if avec_lien else copie,
        sujet=objet(modele.sujet, donnees),
        corps=remplacer(modele.corps, donnees),
        **commun,
    )
    if copie and avec_lien:
        sans_lien = {**donnees, "annulation": PHRASE_COPIE}
        EmailEnFile.objects.create(
            destinataire=copie,
            sujet=objet(modele.sujet, sans_lien),
            corps=remplacer(modele.corps, sans_lien),
            est_copie=True,
            **commun,
        )
    return email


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


def _utc(instant):
    # Les calculs de délai se font en temps universel : « 24 h avant » reste 24 h réelles au changement d'heure
    # (une soustraction sur une heure de Paris garderait l'heure murale).
    return instant.astimezone(dt.UTC)


def heure_du_rappel(seance, delai=None):
    return _utc(seance.debut) - (delai or delai_rappel())


def rappel_deja_du(inscriptions):
    """Inscriptions dont l'heure du rappel est passée : le message qui vient d'être envoyé en tient lieu."""
    maintenant = _utc(timeutils.now())
    delai = delai_rappel()
    pks = [
        i.pk for i in inscriptions
        if i.statut == Inscription.Statut.INSCRIT and heure_du_rappel(i.seance, delai) <= maintenant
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
    """Met en file les rappels dus : séances prévues qui commencent dans le délai réglé (48 h par défaut).

    Un rappel par inscription (champ `rappel_le`), seulement pour les inscrits qui ont une adresse e-mail ; une
    séance déjà commencée n'en reçoit plus. Renvoie le nombre de rappels mis en file.
    """
    modele = ModeleEmail.objects.filter(code=Code.RAPPEL_SEANCE).first()
    if modele is None or not modele.actif:
        return 0
    maintenant = _utc(timeutils.now())
    horizon = maintenant + delai_rappel(modele)
    local = maintenant.astimezone(timeutils.PARIS)
    candidates = (
        Inscription.objects.filter(
            statut=Inscription.Statut.INSCRIT,
            rappel_le__isnull=True,
            participant__actif=True,
            seance__statut=Seance.Statut.PREVUE,
            seance__date__lte=horizon.astimezone(timeutils.PARIS).date(),
        )
        # Séances pas encore commencées, filtrées en base : celles du jour déjà commencées ne prennent pas la
        # place des suivantes dans la limite.
        .filter(Q(seance__date__gt=local.date()) | Q(seance__date=local.date(), seance__heure_debut__gt=local.time()))
        .exclude(participant__email="")
        .select_related("participant", "seance__activite", "seance__lieu")
        .order_by("seance__date", "seance__heure_debut")
    )
    nombre = 0
    for inscription in candidates[:limite]:
        if not maintenant < inscription.seance.debut <= horizon:
            continue
        with transaction.atomic():
            # Séance relue sous verrou (comme pendant une modification ou une annulation) : le rappel porte
            # l'horaire et le lieu à jour, jamais ceux d'avant une modification en cours.
            seance = (
                Seance.objects.select_for_update(of=("self",)).select_related("activite", "lieu")
                .filter(pk=inscription.seance_id).first()
            )
            if seance is None or seance.statut != Seance.Statut.PREVUE or not maintenant < seance.debut <= horizon:
                continue
            verrou = (
                Inscription.objects.select_for_update(skip_locked=True)
                .filter(pk=inscription.pk, statut=Inscription.Statut.INSCRIT, rappel_le__isnull=True)
                .first()
            )
            if verrou is None:
                continue
            if mettre_en_file(inscription.participant, seance, Code.RAPPEL_SEANCE, modele=modele):
                nombre += 1
            Inscription.objects.filter(pk=inscription.pk).update(rappel_le=maintenant)
    return nombre


def oublier_rappels(seance, horaire_change=True):
    """Séance modifiée : un rappel encore en file (ancien horaire ou ancien lieu) ne part plus et sera refait ; si
    l'horaire a changé, le rappel est aussi refait pour tous tant qu'il n'est pas encore dû."""
    en_file = EmailEnFile.objects.filter(code=Code.RAPPEL_SEANCE, seance=seance, statut=EmailEnFile.Statut.A_ENVOYER)
    personnes = set(en_file.values_list("participant_id", flat=True))
    en_file.update(statut=EmailEnFile.Statut.INUTILE)
    inscrits = seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT)
    if horaire_change and heure_du_rappel(seance) > _utc(timeutils.now()):
        inscrits.update(rappel_le=None)
    elif personnes:
        inscrits.filter(participant_id__in=personnes).update(rappel_le=None)


def rappel_encore_utile(message):
    """Un rappel resté en file (serveur de messagerie indisponible…) ne part plus si la séance a commencé ou est
    annulée, ou si la personne n'y est plus inscrite."""
    seance = message.seance
    if seance is None or message.participant_id is None:
        return False
    if seance.statut != Seance.Statut.PREVUE or seance.est_commencee():
        return False
    return Inscription.objects.filter(
        participant_id=message.participant_id, seance=seance, statut=Inscription.Statut.INSCRIT
    ).exists()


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
            if message.code == Code.RAPPEL_SEANCE and not rappel_encore_utile(message):
                message.statut = EmailEnFile.Statut.INUTILE
                message.save(update_fields=["statut"])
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
                    if message.est_copie:
                        recu = EmailEnFile.objects.filter(
                            code=message.code, participant_id=message.participant_id, seance_id=message.seance_id,
                            est_copie=False, statut=EmailEnFile.Statut.ENVOYE,
                        ).exists()
                        journal.noter(None, C.EMAIL, "copie_abandonnee",
                                      f"Copie au service non remise après {message.tentatives} tentatives "
                                      f"({message.code or 'e-mail'}) : vérifier l’adresse du service"
                                      + (" (la personne a reçu son e-mail)" if recu else ""),
                                      participant=message.participant)
                    else:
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
