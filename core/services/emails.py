"""E-mails aux participants (section 11) : file d'envoi avec nouvelles tentatives, liste « À contacter ».

- Les textes et les réglages (envoyé ou non, copie au service, délai du rappel) se changent dans l'administration
  (ModeleEmail). Seuls les repères de la liste REPERES sont remplacés (« {prenom} », « {activite} »…) : aucun code
  n'est exécuté, rien d'autre n'est lisible.
- E-mails d'information (passage depuis la liste d'attente, séance modifiée ou annulée) : une personne sans e-mail,
  ou un e-mail désactivé, l'ajoute à la liste « À contacter » (RG-20) — elle est toujours prévenue.
- E-mails de service (confirmation d'inscription, rappel avant la séance, confirmation d'une annulation faite avec
  le lien) : envoyés seulement s'ils sont activés et si la personne a une adresse ; les deux premiers contiennent son
  lien personnel d'annulation, à durée limitée (`core/services/lien_personnel.py`).
- L'envoi réel est fait par la commande `envoyer_emails` (timer systemd chaque minute), qui prépare aussi les
  rappels dus. Les e-mails aux collègues (mot de passe, invitation, avis au DPO) passent par la même file :
  `core/services/emails_agents.py`.
"""

import datetime as dt
import logging
import re
import smtplib

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.urls import reverse

from core import journal, timeutils
from core.journal import C
from core.models import AContacter, EmailEnFile, Inscription, ModeleEmail, Parametres, Seance
from core.services import emails_agents, lien_personnel

logger = logging.getLogger("seniors.emails")

Code = ModeleEmail.Code

REPERES = (
    "prenom", "nom", "activite", "date", "heure", "heure_fin", "lieu", "service", "telephone_service", "changements",
    "motif", "seances", "annulation",
)
AIDE_REPERES = {
    "prenom": "prénom de la personne",
    "nom": "nom de la personne",
    "activite": "nom de l’activité",
    "date": "date de la séance (« mardi 10 novembre »)",
    "heure": "heure de début",
    "heure_fin": "heure de fin",
    "lieu": "lieu de la séance, avec son site et l’adresse du site",
    "service": "nom du service",
    "telephone_service": "téléphone du service (Régler les paramètres ; vide s’il n’est pas renseigné)",
    "changements": "ce qui a changé (modification de séance)",
    "motif": "motif de l’annulation",
    "seances": "liste des séances de l’inscription (une ligne par séance)",
    "annulation": "phrase avec le lien personnel pour annuler sa venue, sans compte",
}
_REPERE = re.compile(r"\{(\w+)\}")
# E-mails du lien de pointage d'un intervenant extérieur, et alerte au service (core/services/lien_pointage.py).
CODE_LIEN_POINTAGE = "lien_pointage"
CODE_ALERTE_ABSENTS = "alerte_absents_lien"
# Délais avant chaque nouvelle tentative (minutes) ; au-delà, l'e-mail est marqué en échec définitif.
DELAIS_MINUTES = (5, 15, 60, 180, 720)
DELAI_RAPPEL_PAR_DEFAUT = 48  # deux jours avant : une annulation après le rappel n'est pas tardive

# Ordre d'affichage dans l'administration et moment de l'envoi.
ORDRE = (
    Code.INSCRIPTION_CONFIRMEE, Code.RAPPEL_SEANCE, Code.INSCRIT_DEPUIS_ATTENTE, Code.SEANCE_MODIFIEE,
    Code.SEANCE_ANNULEE, Code.ANNULATION_PAR_LIEN,
)
QUAND = {
    Code.INSCRIPTION_CONFIRMEE: "Quand un agent inscrit la personne (un seul e-mail pour une inscription chaque "
    "semaine) ou confirme une inscription « à confirmer ».",
    Code.RAPPEL_SEANCE: "Avant chaque séance où la personne est inscrite.",
    Code.INSCRIT_DEPUIS_ATTENTE: "Quand une place se libère et que la personne passe de la liste d’attente aux "
    "inscrits.",
    Code.SEANCE_MODIFIEE: "Quand l’horaire, le lieu ou l’intervenant d’une séance change.",
    Code.SEANCE_ANNULEE: "Quand une séance est annulée.",
    Code.ANNULATION_PAR_LIEN: "Quand la personne annule sa venue, ou quitte une liste d’attente, avec le lien "
    "personnel de ses e-mails. Si ce n’était pas elle, elle peut ainsi prévenir le service.",
}

RAISON_DU_CODE = {
    Code.INSCRIT_DEPUIS_ATTENTE: AContacter.Raison.INSCRIT_DEPUIS_ATTENTE,
    Code.SEANCE_MODIFIEE: AContacter.Raison.SEANCE_MODIFIEE,
    Code.SEANCE_ANNULEE: AContacter.Raison.SEANCE_ANNULEE,
}
# Messages d'information : la personne doit être prévenue, par e-mail ou à défaut par téléphone (RG-19, RG-20).
INFORMATION = tuple(RAISON_DU_CODE)


def reperes_utilises(texte):
    return set(_REPERE.findall(texte or ""))


def remplacer(texte, valeurs):
    return _REPERE.sub(lambda m: str(valeurs[m.group(1)]) if m.group(1) in valeurs else m.group(0), texte)


def objet(texte, valeurs):
    """Objet de l'e-mail sur une seule ligne (un repère sur plusieurs lignes, comme {seances}, le ferait refuser par
    le serveur de messagerie à chaque essai)."""
    return " ".join(remplacer(texte, valeurs).split())[:250]


# --- Lien personnel d'annulation -----------------------------------------------------------------------------


def jeton_annulation(participant):
    """Jeton actuel du lien personnel (créé s'il manque), refabriqué : il n'est jamais gardé en base. Pour un e-mail,
    mettre_en_file passe par lien_personnel.pour_un_email, qui fixe sa durée de validité et remplace un lien expiré ;
    le lien n'est mis dans le texte qu'au moment de l'envoi."""
    return lien_personnel.jeton_actuel(participant)


def lien_annulation(participant):
    """Adresse du lien personnel : elle ouvre la page de la personne puis redirige vers une adresse sans jeton."""
    return lien_personnel.adresse(jeton_annulation(participant))


def lien_actif(participant, parametres):
    return parametres.annulation_par_lien and participant.actif


def phrase_annulation(participant, parametres):
    if lien_actif(participant, parametres):
        # Le repère LIEN est remplacé par le lien au moment de l'envoi (corps_a_envoyer) : le texte gardé dans la
        # file, et montré dans le suivi, ne contient jamais le jeton (audit du 21 décembre 2026, PUB-05).
        return (
            "Vous ne pourrez pas venir ? Prévenez-nous avec votre lien personnel, sans compte ni mot de passe :\n"
            f"{LIEN}\nVotre place pourra être proposée à une autre personne."
        )
    return f"Vous ne pourrez pas venir ? Merci de prévenir le {parametres.nom_service} au plus vite."


def coordonnees_service(parametres):
    """Lignes « pour nous joindre » des e-mails : seulement ce qui est renseigné dans les paramètres."""
    lignes = []
    if parametres.telephone_service:
        lignes.append(f"Téléphone : {parametres.telephone_service}")
    if parametres.horaires_service:
        lignes.append(f"Horaires : {parametres.horaires_service}")
    if parametres.adresse_postale_service:
        lignes.append("Adresse : " + ", ".join(
            ligne.strip() for ligne in parametres.adresse_postale_service.splitlines() if ligne.strip()
        ))
    return f"Pour joindre le {parametres.nom_service} :\n" + "\n".join(lignes) if lignes else ""


def pied_donnees():
    """Fin de chaque e-mail aux participants : coordonnées du service (si elles sont renseignées) et lien vers la
    mention d'information (RGPD), page sans compte."""
    contact = coordonnees_service(Parametres.charger())
    return (f"\n\n—\n{contact + chr(10) if contact else ''}"
            f"Vos données personnelles : {settings.SENIORS_SITE_URL}{reverse('confidentialite')}")


# Repère du lien personnel dans le texte gardé (le même que pour les e-mails aux collègues) ; à l'envoi, le lien
# lui-même, ou LIEN_REMPLACE si la fiche a reçu un autre lien depuis.
LIEN = emails_agents.LIEN
LIEN_REMPLACE = "(ce lien a été remplacé depuis : votre prochain e-mail contiendra le nouveau ; vous pouvez aussi " \
                "prévenir le service)"

# La copie au service ne reproduit pas le lien personnel : quiconque lit la boîte du service pourrait sinon annuler
# la venue de la personne en son nom.
PHRASE_COPIE = "[Copie pour le service : la personne a reçu son lien personnel d’annulation, non reproduit ici.]"


# --- Préparation des messages ------------------------------------------------------------------------------


def ligne_seance(seance, inscription=None):
    texte = (
        f"- {timeutils.date_longue(seance.date)} de {timeutils.heure_courte(seance.heure_debut)} à "
        f"{timeutils.heure_courte(seance.heure_fin)}, {seance.lieu_complet}"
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
        "lieu": seance.lieu_complet,
        "service": parametres.nom_service,
        "telephone_service": parametres.telephone_service,
        "changements": "",
        "motif": "",
        "seances": ligne_seance(seance),
    }
    # Le lien n'est créé que si le texte l'utilise.
    if modele is None or "{annulation}" in modele.corps + modele.sujet:
        donnees["annulation"] = phrase_annulation(participant, parametres)
    donnees.update({k: v for k, v in extra.items() if k in REPERES})
    return donnees


def mettre_en_file(participant, seance, code, *, modele=None, derniere_seance=None, **extra):
    """Met l'e-mail en file s'il est activé et si la personne a une adresse ; renvoie l'EmailEnFile ou None.

    Lien personnel d'annulation : il fonctionnera jusqu'à la durée réglée après la dernière séance citée
    (`derniere_seance`, par défaut la date de `seance`). Copie au service : dans le même message, sauf si le texte
    contient le lien ; la copie part alors à part, sans le lien.
    """
    modele = modele or ModeleEmail.objects.get(code=code)
    if not participant.email or not modele.actif or participant.limitee_le is not None:
        return None  # utilisation des données limitée (core/services/limitation.py) : aucun e-mail
    parametres = Parametres.charger()
    empreinte = ""
    if "{annulation}" in modele.corps + modele.sujet and lien_actif(participant, parametres):
        # Adresse et lien relus ensemble : une adresse corrigée entre-temps ne reçoit jamais le nouveau lien.
        empreinte = lien_personnel.pour_un_email(participant, derniere_seance or seance.date) or ""
        if not participant.email:
            return None
    donnees = valeurs(participant, seance, modele, **extra)
    copie = parametres.adresse_service if modele.copie_service else ""
    avec_lien = "annulation" in donnees and lien_actif(participant, parametres)
    commun = {"code": code, "participant": participant, "seance": seance, "prochaine_tentative": timeutils.now()}
    email = EmailEnFile.objects.create(
        destinataire=participant.email,
        copie="" if avec_lien else copie,
        sujet=objet(modele.sujet, {**donnees, "annulation": ""}),  # jamais de lien dans l'objet
        corps=remplacer(modele.corps, donnees) + pied_donnees(),
        lien_empreinte=empreinte if avec_lien else "",
        **commun,
    )
    if copie and avec_lien:
        sans_lien = {**donnees, "annulation": PHRASE_COPIE}
        EmailEnFile.objects.create(
            destinataire=copie,
            sujet=objet(modele.sujet, sans_lien),
            corps=remplacer(modele.corps, sans_lien) + pied_donnees(),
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
    if participant.limitee_le is not None:
        detail = (f"{detail} (utilisation des données limitée : pas d’e-mail)" if detail
                  else "Utilisation des données limitée : pas d’e-mail")
    elif participant.email:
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
                           derniere_seance=max(i.seance.date for i in citees),
                           seances="\n".join(ligne_seance(i.seance, i) for i in citees))
    if email is not None:
        rappel_deja_du(inscrites)
    # E-mails créés par l'administration pour le moment « à l'inscription » (même si la confirmation est désactivée).
    from core.services import emails_automatiques

    emails_automatiques.a_l_inscription(participant, inscrites)
    return email


def confirmer_annulation(participant, inscription):
    """Annulation faite par la personne avec son lien : court e-mail de confirmation, mis en file (envoyé par la
    commande envoyer_emails, jamais pendant la requête). Si ce n'était pas elle, elle peut ainsi prévenir le service."""
    modele = ModeleEmail.objects.get(code=Code.ANNULATION_PAR_LIEN)
    modele.actif = True  # toujours envoyé : seul son texte se règle
    return mettre_en_file(participant, inscription.seance, Code.ANNULATION_PAR_LIEN, modele=modele,
                          seances=ligne_seance(inscription.seance))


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
            participant__limitee_le__isnull=True,  # utilisation limitée (RGP-13) : le rappel attend la levée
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
    from core.services import emails_automatiques

    emails_automatiques.oublier_avant(seance)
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


def _libelle(code):
    """Nom lisible de l'e-mail pour le journal (« Rappel avant la séance », nom d'un e-mail créé…)."""
    from core.services import emails_automatiques

    return emails_automatiques.libelle(code, emails_automatiques.libelles()) if code else "e-mail"


def _encore_utile(message):
    from core.services import emails_automatiques

    if emails_agents.est_pour_agent(message.code):
        return emails_agents.encore_utile(message)
    if message.participant_id is not None and message.participant.limitee_le is not None:
        return False  # utilisation des données limitée après la mise en file (copie au service comprise)
    if message.code == Code.RAPPEL_SEANCE:
        return rappel_encore_utile(message)
    if emails_automatiques.est_automatique(message.code):
        return emails_automatiques.encore_utile(message)
    if message.code == CODE_LIEN_POINTAGE:
        from core.services import lien_pointage

        return lien_pointage.encore_utile(message)
    return True


def corps_a_envoyer(message):
    """Texte envoyé : celui de la file, avec le lien personnel fabriqué à l'instant (jamais enregistré)."""
    if emails_agents.est_pour_agent(message.code):
        return emails_agents.corps_a_envoyer(message)
    if LIEN not in message.corps or message.est_copie:
        return message.corps
    if not message.lien_empreinte:
        # Texte masqué sans lien connu (e-mail préparé avant le passage aux empreintes, puis renvoyé).
        return message.corps.replace(LIEN, LIEN_REMPLACE)
    from core.services import lien_pointage  # import tardif : lien_pointage dépend des règles d'inscription

    if message.code == CODE_LIEN_POINTAGE:
        lien = lien_pointage.adresse_pour_envoi(message)
    else:
        lien = lien_personnel.adresse_pour_envoi(message)
    return message.corps.replace(LIEN, lien or LIEN_REMPLACE)


# Ordre d'envoi d'une passe (MET-03) : d'abord les e-mails d'information qui changent ce que la personne va faire
# (séance annulée ou modifiée, place obtenue depuis la liste d’attente, lien de pointage, alerte des absents, e-mails
# aux collègues), puis les autres (confirmations…), enfin les rappels.
_INFORMATION = (Code.SEANCE_ANNULEE, Code.INSCRIT_DEPUIS_ATTENTE, Code.SEANCE_MODIFIEE, CODE_LIEN_POINTAGE,
                CODE_ALERTE_ABSENTS, *emails_agents.GENRES)
_RAPPELS = (Code.RAPPEL_SEANCE, "rappel_renouvellement")
# Une passe s'arrête d'elle-même avant la limite de l'unité systemd (TimeoutStartSec=15min) : le reste part à la
# passe suivante, une minute plus tard.
DUREE_MAX_PASSE = dt.timedelta(minutes=10)


class OuvertureImpossible(Exception):  # noqa: N818
    """Connexion au serveur de messagerie impossible (l'erreur d'origine est dans __cause__)."""


def _ordre_d_envoi():
    return Case(When(code__in=_INFORMATION, then=Value(0)), When(code__in=_RAPPELS, then=Value(2)),
                default=Value(1), output_field=IntegerField())


def _echec(message, resume):
    """Envoi manqué : nouvelle tentative plus tard, ou abandon après la dernière. Renvoie vrai en cas d'abandon."""
    message.tentatives += 1
    message.derniere_erreur = resume[:250]
    if message.tentatives <= len(DELAIS_MINUTES):
        delai = DELAIS_MINUTES[message.tentatives - 1]
        message.prochaine_tentative = timeutils.now() + dt.timedelta(minutes=delai)
        return False
    message.statut = EmailEnFile.Statut.ECHEC
    message.corps = masquer_liens(message.corps)  # un lien encore en clair (ancien e-mail)
    logger.warning("E-mail %s abandonné après %s tentatives", message.uuid, message.tentatives)
    if message.est_copie:
        recu = EmailEnFile.objects.filter(
            code=message.code, participant_id=message.participant_id, seance_id=message.seance_id,
            est_copie=False, statut=EmailEnFile.Statut.ENVOYE,
        ).exists()
        journal.noter(None, C.EMAIL, "copie_abandonnee",
                      f"Copie au service non remise après {message.tentatives} tentatives "
                      f"({_libelle(message.code)}) : vérifier l’adresse du service"
                      + (" (la personne a reçu son e-mail)" if recu else ""),
                      participant=message.participant)
    elif emails_agents.est_pour_agent(message.code):
        journal.noter(None, C.EMAIL, "email_agent_non_envoye",
                      f"E-mail « {message.sujet} » non remis après {message.tentatives} tentatives "
                      f"({_libelle(message.code)}) : "
                      f"{explication_erreur(message.derniere_erreur)[1]}",
                      cible_agent=message.agent)
    elif message.code in ("rappel_renouvellement", CODE_ALERTE_ABSENTS):
        journal.noter(None, C.EMAIL, "email_abandonne",
                      f"E-mail abandonné après {message.tentatives} tentatives "
                      f"({_libelle(message.code)}) : vérifier l’adresse {message.destinataire}")
    else:
        journal.noter(None, C.EMAIL, "email_abandonne",
                      f"E-mail abandonné après {message.tentatives} tentatives "
                      f"({_libelle(message.code)}) : prévenir la personne par téléphone",
                      participant=message.participant)
        _a_prevenir(message, f"« {message.sujet} » non remis : "
                             f"{explication_erreur(message.derniere_erreur)[1]}")
    return True


def _a_envoyer(pk):
    """Message verrouillé, s'il est encore à envoyer et utile (sinon marqué « plus utile ») ; sinon None."""
    message = EmailEnFile.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
    if message is None or message.statut != EmailEnFile.Statut.A_ENVOYER:
        return None
    if not _encore_utile(message):
        message.statut = EmailEnFile.Statut.INUTILE
        message.save(update_fields=["statut"])
        return None
    return message


def envoyer_file(limite=100):
    """Envoie les e-mails dus. Renvoie (envoyés, échecs de cette passe, abandons définitifs de cette passe).

    MET-03 : une seule connexion au serveur de messagerie pour toute la passe. Si le serveur ne répond pas ou refuse
    les réglages de l'application (côté « serveur » de explication_erreur), la passe s'arrête aussitôt : chaque
    e-mail dû reçoit le même échec, sans nouvel essai (une seule attente de EMAIL_TIMEOUT au lieu d'une par e-mail),
    et repart à sa prochaine tentative, comme avant. Une adresse refusée n'arrête pas la passe."""
    envoyes = echecs = abandons = 0
    debut = timeutils.now()
    a_traiter = list(
        EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER, prochaine_tentative__lte=debut)
        .order_by(_ordre_d_envoi(), "prochaine_tentative", "pk")
        .values_list("pk", flat=True)[:limite]
    )
    connexion = get_connection()
    etat = {"ouverte": False, "partis": 0, "reouverte": False}
    panne = None  # résumé de l'erreur du serveur qui a arrêté la passe

    def fermer():
        if etat["ouverte"]:
            etat["ouverte"] = False
            try:
                connexion.close()
            except Exception as erreur:  # noqa: BLE001 — connexion déjà coupée par le serveur
                logger.info("Fermeture de la connexion à la messagerie : %s", resume_erreur(erreur))

    def ouvrir():
        try:
            connexion.open()
        except Exception as erreur:
            # Connexion à moitié ouverte (avant STARTTLS ou l'identification) : jamais réutilisée.
            try:
                connexion.close()
            except Exception as autre:  # noqa: BLE001
                logger.info("Fermeture de la connexion à la messagerie : %s", resume_erreur(autre))
            connexion.connection = None
            raise OuvertureImpossible(erreur) from erreur
        etat["ouverte"] = True

    def expedier(courriel):
        try:
            if not etat["ouverte"]:
                ouvrir()
            courriel.send(fail_silently=False)
        except smtplib.SMTPServerDisconnected:
            # Certains relais coupent la connexion après un nombre d'e-mails : une seule reconnexion par passe.
            if not etat["partis"] or etat["reouverte"]:
                raise
            etat["reouverte"] = True
            fermer()
            ouvrir()
            courriel.send(fail_silently=False)
        etat["partis"] += 1

    try:
        for pk in a_traiter:
            if panne is None and timeutils.now() - debut > DUREE_MAX_PASSE:
                break
            with transaction.atomic():
                message = _a_envoyer(pk)
                if message is None:
                    continue
                if panne is not None:
                    # Serveur en panne : même échec pour les e-mails dus qui restent, sans nouvel essai.
                    echecs += 1
                    abandons += _echec(message, panne)
                    message.save()
                    continue
                courriel = EmailMessage(
                    subject=message.sujet,
                    # Lien personnel fabriqué à l'instant, jamais enregistré.
                    body=corps_a_envoyer(message),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[message.destinataire],
                    cc=[message.copie] if message.copie else [],
                    connection=connexion,
                )
                try:
                    expedier(courriel)
                except Exception as erreur:  # noqa: BLE001 — serveur de messagerie indisponible, refus…
                    echecs += 1
                    ouverture = isinstance(erreur, OuvertureImpossible)
                    resume = resume_erreur(erreur.__cause__ if ouverture else erreur)
                    abandons += _echec(message, resume)
                    # Connexion impossible (quelle que soit l'erreur) ou refus du serveur : la passe s'arrête.
                    if ouverture or explication_erreur(resume)[0] == SERVEUR:
                        panne = resume
                        logger.warning("Messagerie indisponible (%s) : passe arrêtée, e-mails reportés", resume)
                else:
                    message.tentatives += 1
                    envoyes += 1
                    message.statut = EmailEnFile.Statut.ENVOYE
                    message.envoye_le = timeutils.now()
                    message.derniere_erreur = ""
                    # Un e-mail mis en file avant le passage aux empreintes peut encore contenir un lien en clair :
                    # une fois parti, le texte gardé ne le contient plus.
                    message.corps = masquer_liens(message.corps)
                    _remis_finalement(message)
                message.save()
    finally:
        fermer()
    return envoyes, echecs, abandons


# --- Suivi des e-mails (RG-32) -------------------------------------------------------------------------------

ADRESSE, SERVEUR, AUTRE = "adresse", "serveur", "autre"
_EXPLICATIONS = (
    (("SMTPRecipientsRefused",), ADRESSE,
     "adresse refusée par la messagerie (erronée, ou n’existe plus ?) : vérifiez-la avec la personne"),
    (("SMTPAuthenticationError", "SMTPSenderRefused", "SMTPNotSupportedError", "SMTPHeloError"), SERVEUR,
     "le serveur de messagerie refuse les réglages de l’application (identifiant, expéditeur) : voir avec la DSI"),
    (("SSLError", "SSLCertVerificationError", "SSLZeroReturnError", "SSLEOFError"), SERVEUR,
     "chiffrement impossible avec le serveur de messagerie : voir avec la DSI"),
    (("SMTPConnectError", "SMTPServerDisconnected", "ConnectionError", "ConnectionRefusedError",
      "ConnectionResetError", "ConnectionAbortedError", "BrokenPipeError", "TimeoutError", "timeout", "gaierror",
      "OSError"), SERVEUR,
     "serveur de messagerie injoignable (panne ou réglage)"),
    (("SMTPDataError",), AUTRE, "message refusé par la messagerie"),
)
LIBELLES_CODE = {**dict(Code.choices), CODE_LIEN_POINTAGE: "Lien de pointage (intervenant extérieur)",
                 CODE_ALERTE_ABSENTS: "Pointage par lien à vérifier (au service)",
                 "rappel_renouvellement": "Rappel du renouvellement (aux collègues)", **emails_agents.LIBELLES}
# Liens personnels (jeton dans l'adresse), au début du chemin : pas le lien d'un agent vers /accueil/pointage/….
_LIEN_PERSONNEL = re.compile(r"https?://[^/\s]+/(annuler|pointage|connexion/mot-de-passe)/\S*")


def resume_erreur(erreur):
    """Type de l'erreur et code SMTP éventuel : jamais le texte du serveur (il peut citer des adresses)."""
    code = getattr(erreur, "smtp_code", None)
    if isinstance(erreur, smtplib.SMTPRecipientsRefused) and erreur.recipients:
        code = next(iter(erreur.recipients.values()))[0]
    return f"{type(erreur).__name__} {code}" if code else type(erreur).__name__


def explication_erreur(resume):
    """(côté, phrase) : « adresse » = l'adresse de la personne pose problème ; « serveur » = la messagerie."""
    if not resume:
        return "", ""
    nom = resume.split()[0]
    for noms, cote, phrase in _EXPLICATIONS:
        if nom in noms:
            return cote, phrase
    return AUTRE, f"erreur technique ({nom})"


def masquer_liens(texte):
    """Le lien personnel d'annulation ou de pointage ne s'affiche jamais dans le suivi."""
    return _LIEN_PERSONNEL.sub("[lien personnel, masqué]", texte)


def _a_prevenir(message, detail, par=None):
    """Ajoute la personne à « À contacter » pour cet e-mail (une seule ligne ouverte par e-mail)."""
    if message.participant_id is None or message.est_copie:
        return None
    if AContacter.objects.filter(email=message, prevenu_le__isnull=True).exists():
        return None
    return AContacter.objects.create(participant_id=message.participant_id, seance_id=message.seance_id,
                                     raison=AContacter.Raison.EMAIL_NON_REMIS, detail=detail[:250], email=message)


def _remis_finalement(message):
    """Un nouvel envoi a réussi : la personne n'est plus « à contacter » pour cet e-mail."""
    maintenant = timeutils.now()
    for ligne in AContacter.objects.filter(email=message, prevenu_le__isnull=True):
        ligne.prevenu_le = maintenant
        ligne.detail = f"{ligne.detail} — finalement remis le {timeutils.date_heure(maintenant)}"[:250]
        ligne.save(update_fields=["prevenu_le", "detail"])


def peut_etre_renvoye(message):
    if message.statut != EmailEnFile.Statut.ECHEC:
        return False
    if message.seance is not None and message.seance.est_commencee():
        # Trop tard : confirmation, rappel ou changement d'une séance déjà commencée. Un e-mail créé par
        # l'administration pour « après la séance » peut, lui, être renvoyé.
        from core.services import emails_automatiques

        if not emails_automatiques.apres_la_seance(message.code):
            return False
    # E-mails aux collègues : jamais renvoyés d'ici (« Renvoyer le lien d'accès » sur la fiche du collègue).
    return message.participant_id is not None or message.est_copie or message.code == CODE_LIEN_POINTAGE


def _remettre_en_file(message):
    message.statut = EmailEnFile.Statut.A_ENVOYER
    message.tentatives = 0
    message.prochaine_tentative = timeutils.now()
    message.derniere_erreur = ""
    message.save(update_fields=["statut", "tentatives", "prochaine_tentative", "derniere_erreur"])


def renvoyer(par, message):
    if not peut_etre_renvoye(message):
        raise ValueError("Cet e-mail ne peut plus être renvoyé.")
    _remettre_en_file(message)
    journal.noter(par, C.EMAIL, "email_renvoye", f"E-mail renvoyé : « {message.sujet} »",
                  participant=message.participant, seance=message.seance)


def echecs_a_renvoyer(jours=7):
    depuis = timeutils.now() - dt.timedelta(days=jours)
    return [m for m in EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ECHEC, cree_le__gte=depuis)
            .select_related("seance") if peut_etre_renvoye(m)]


def renvoyer_echecs(par, jours=7):
    """Après une panne de la messagerie : renvoie les échecs récents encore utiles."""
    messages_ = echecs_a_renvoyer(jours)
    for message in messages_:
        _remettre_en_file(message)
    if messages_:
        journal.noter(par, C.EMAIL, "emails_renvoyes", f"{len(messages_)} e-mail(s) en échec renvoyé(s)")
    return len(messages_)


def signaler_non_recu(par, message):
    """La personne dit ne pas avoir reçu un e-mail parti : elle passe dans « À contacter »."""
    if message.statut != EmailEnFile.Statut.ENVOYE:
        raise ValueError("Seul un e-mail parti peut être signalé « non reçu ».")
    envoye = timeutils.date_heure(message.envoye_le) if message.envoye_le else ""
    ligne = _a_prevenir(message, f"« {message.sujet} » parti le {envoye}, mais non reçu (signalé par "
                                 f"{par.nom_complet})")
    if ligne is not None:
        journal.noter(par, C.EMAIL, "email_non_recu", f"E-mail signalé non reçu : « {message.sujet} »",
                      participant=message.participant, seance=message.seance)
    return ligne


def messagerie_en_panne():
    """Vrai si des e-mails attendent une nouvelle tentative : la messagerie a refusé ou n'a pas répondu."""
    return EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER, tentatives__gte=1).exists()


def etat_envoi():
    """Pour l'écran de suivi : les e-mails partent-ils en ce moment ?"""
    en_attente = EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER)
    en_reessai = en_attente.filter(tentatives__gte=1).order_by("cree_le")
    premier = en_reessai.first()
    dernier = EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ENVOYE).order_by("-envoye_le").first()
    return {
        "en_attente": en_attente.count(),
        "en_reessai": en_reessai.count(),
        "bloque_depuis": premier.cree_le if premier else None,
        "explication": explication_erreur(premier.derniere_erreur)[1] if premier else "",
        "dernier_envoi": dernier.envoye_le if dernier else None,
    }
