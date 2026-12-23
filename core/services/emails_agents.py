"""E-mails aux collègues (comptes de l'application) : par la même file d'envoi que les e-mails aux participants.

Aucun e-mail aux collègues ne part pendant une requête. La page répond tout de suite, dans le même temps que l'adresse
existe ou non, et une messagerie lente ou en panne ne bloque pas le site : la minuterie seniors-emails envoie la file
chaque minute (commande envoyer_emails), avec les nouvelles tentatives et le suivi de l'administration (« Suivre les
e-mails envoyés »).

Lien personnel (choisir son mot de passe…) : jamais gardé. La file garde le texte avec le repère LIEN à sa place ; le
lien est fabriqué au moment de l'envoi, pour le compte tel qu'il est alors, et n'existe qu'en mémoire. Ni la base, ni
l'écran de suivi, ni le journal ne le contiennent. L'e-mail ne part pas si le compte a changé entre-temps (désactivé,
autre adresse, autre mode de connexion).

Le suivi ne les montre qu'aux comptes concernés (codes_visibles) et ne permet pas de les renvoyer : pour un nouveau
lien d'accès, « Renvoyer le lien d'accès » depuis la fiche du collègue (droit de régler les comptes).

Pour un nouvel e-mail aux collègues : le déclarer dans GENRES (libellé du suivi, condition d'envoi, fabrique du lien
s'il en a un) et dans codes_visibles, puis appeler mettre_en_file(agent, code, sujet, corps).

Les textes de ces e-mails (invitation, mot de passe oublié, accès par l'annuaire ou Microsoft, activation, avis de
sécurité) et les demandes « Mot de passe oublié » sont plus bas : ils étaient dans accounts/mails.py, déplacés ici
pour que core ne dépende pas de l'application accounts (constat COD-06). « Mot de passe oublié » : la page
n'enregistre que l'empreinte de l'adresse tapée (DemandeMotDePasse), sans chercher le compte ; la minuterie d'envoi
traite ces demandes (traiter_demandes) : compte, limites, mise en file.
"""

import datetime as dt
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core import journal, timeutils
from core.jetons_mot_de_passe import jeton_invitation, jeton_oubli
from core.journal import C
from core.models import Agent, DemandeMotDePasse, EmailEnFile, ModeConnexion, Parametres
from core.services import activation

# Repère du lien dans le texte gardé : c'est aussi ce que montre l'écran de suivi.
LIEN = "[lien personnel, masqué]"

MOT_DE_PASSE = "agent_mot_de_passe"
INVITATION = "agent_invitation"
BIENVENUE = "agent_bienvenue"
DEMANDE_DONNEES = "agent_demande_donnees"
# Audit du 21 décembre 2026 (DRO-02) : avis de sécurité, sans lien, à l'adresse du compte (l'ancienne si elle change).
AVIS_COMPTE = "agent_avis_compte"
ACTIVATION = "agent_activation"
ALERTE_SECURITE = "alerte_securite"
# Audit du 21 décembre 2026 (DRO-06) : avis aux administrateurs et au DPO d'un changement de texte (core/services/
# textes_emails.py). Le DPO peut ne pas avoir de compte : l'e-mail part alors à son adresse (mettre_en_file_adresse).
AVIS_TEXTES = "agent_avis_textes"


def _local_actif(agent):
    return agent.is_active and agent.mode_connexion == ModeConnexion.LOCAL


def _externe_actif(agent):
    return agent.is_active and agent.mode_connexion != ModeConnexion.LOCAL


def _adresse_dpo_connue(adresse):
    from core.services.textes_emails import adresse_dpo_connue

    return adresse_dpo_connue(adresse)


def _lien_invitation(agent):
    return lien_mot_de_passe(agent)


def _lien_oubli(agent):
    """« Mot de passe oublié » : lien valable 1 heure, à compter de l'envoi (AUT-06)."""
    return lien_mot_de_passe(agent, oubli=True)


def _lien_activation(agent):
    return activation.lien(agent)


def _activation_utile(agent):
    return agent.is_active and not agent.a_double_authentification and activation.ouverte(agent)


@dataclass(frozen=True)
class Genre:
    libelle: str
    # Le compte doit-il encore recevoir cet e-mail (vérifié juste avant chaque envoi) ?
    encore_utile: object
    # Fabrique du lien personnel (None : e-mail sans lien).
    lien: object = None
    # L'adresse du compte doit-elle être restée celle de la file ? (Non pour l'avis envoyé à l'ancienne adresse.)
    meme_adresse: bool = True
    # E-mail qui peut partir vers une adresse sans compte (adresse des alertes de sécurité).
    vers_adresse: bool = False
    # Lien facultatif (accès par l'annuaire ou Microsoft : lien d'activation seulement si elle reste à faire).
    lien_facultatif: bool = False
    # E-mail vers une adresse sans compte : fonction(adresse) qui dit, juste avant l'envoi, si cette adresse doit encore
    # le recevoir (None : toujours).
    adresse_encore_valable: object = None


GENRES = {
    MOT_DE_PASSE: Genre("Nouveau mot de passe (collègue)", _local_actif, _lien_oubli),
    INVITATION: Genre("Invitation (collègue)", _local_actif, _lien_invitation),
    BIENVENUE: Genre("Accès par l’annuaire ou Microsoft (collègue)", _externe_actif, _lien_activation,
                     lien_facultatif=True),
    DEMANDE_DONNEES: Genre("Demande sur les données personnelles (collègue habilité)",
                           lambda agent: agent.is_active and agent.donnees_personnelles),
    AVIS_COMPTE: Genre("Avis de sécurité sur un compte (collègue)", lambda agent: True, meme_adresse=False),
    ACTIVATION: Genre("Lien d’activation de la double authentification (collègue)", _activation_utile,
                      _lien_activation),
    ALERTE_SECURITE: Genre("Alerte de sécurité : essais de connexion en série", lambda agent: agent.is_active,
                           vers_adresse=True),
    AVIS_TEXTES: Genre("Avis de changement d’un texte (administrateurs et DPO)", lambda agent: agent.is_active,
                       meme_adresse=False, vers_adresse=True, adresse_encore_valable=_adresse_dpo_connue),
}
LIBELLES = {code: genre.libelle for code, genre in GENRES.items()}


def est_pour_agent(code):
    return code in GENRES


def codes_visibles(droits):
    """Codes des e-mails aux collègues que ce compte voit dans le suivi : invitations, accès et mots de passe pour qui
    règle les comptes ; alertes de sécurité s'il a aussi le journal ou les paramètres ; avis
    des demandes sur les données pour qui a « Données personnelles »."""
    codes = set()
    if droits.peut_gerer_comptes():
        codes |= {MOT_DE_PASSE, INVITATION, BIENVENUE, AVIS_COMPTE, ACTIVATION}
        if droits.peut_voir_journal() or droits.peut_gerer_parametres():
            codes.add(ALERTE_SECURITE)
    if droits.peut_gerer_donnees_personnelles():
        codes.add(DEMANDE_DONNEES)
    if droits.peut_gerer_parametres() or droits.peut_gerer_donnees_personnelles():
        codes.add(AVIS_TEXTES)
    return codes


def codes_caches(droits):
    return set(GENRES) - codes_visibles(droits)


def mettre_en_file(agent, code, sujet, corps, destinataire=None):
    """Met l'e-mail en file pour le compte ; renvoie l'EmailEnFile. Un e-mail avec lien doit contenir le repère
    LIEN (une fois) : le lien y sera mis au moment de l'envoi. `destinataire` : une autre adresse que celle du compte
    (l'ancienne adresse, pour l'avis de sécurité), seulement pour un e-mail sans lien. Sans compte :
    mettre_en_file_adresse."""
    genre = GENRES[code]
    avec_lien = corps.count(LIEN) == 1
    if corps.count(LIEN) > 1 or (genre.lien is None and avec_lien) or (
            genre.lien is not None and not avec_lien and not genre.lien_facultatif):
        raise ValueError("Le repère du lien doit figurer une fois, et seulement dans un e-mail avec lien.")
    if agent is None:
        raise ValueError("Cet e-mail part à un compte (sans compte : mettre_en_file_adresse).")
    return EmailEnFile.objects.create(
        code=code, agent=agent, destinataire=destinataire if destinataire and genre.lien is None else agent.email,
        sujet=" ".join(sujet.split())[:250], corps=corps,
        prochaine_tentative=timeutils.now(),
    )


def mettre_en_file_adresse(adresse, code, sujet, corps):
    """Met en file un e-mail sans lien vers une adresse qui n'est pas celle d'un compte (alerte de sécurité vers
    l'adresse réglée par l'administrateur)."""
    genre = GENRES[code]
    if not genre.vers_adresse or LIEN in corps:
        raise ValueError("Cet e-mail ne peut partir que vers un compte.")
    return EmailEnFile.objects.create(
        code=code, destinataire=adresse, sujet=" ".join(sujet.split())[:250], corps=corps,
        prochaine_tentative=timeutils.now(),
    )


def encore_utile(message):
    """Le compte existe, a toujours la même adresse et doit toujours recevoir cet e-mail."""
    agent = message.agent
    genre = GENRES[message.code]
    if agent is None and genre.vers_adresse:
        # Adresse sans compte : encore la bonne ? (Avis des textes : un compte supprimé entre-temps ne reçoit rien.)
        return genre.adresse_encore_valable is None or bool(genre.adresse_encore_valable(message.destinataire))
    if agent is None or (genre.meme_adresse and agent.email.lower() != message.destinataire.lower()):
        return False
    if genre.lien_facultatif and LIEN in message.corps and not _activation_utile(agent):
        return False  # lien d'activation devenu inutile (activée, ou plus de 72 heures)
    return bool(genre.encore_utile(agent))


def corps_a_envoyer(message):
    """Texte envoyé : celui de la file, avec le lien fabriqué à l'instant s'il en a un (jamais enregistré)."""
    genre = GENRES.get(message.code)
    if genre is None or genre.lien is None or LIEN not in message.corps:
        return message.corps
    return message.corps.replace(LIEN, genre.lien(message.agent), 1)


# --- Textes des e-mails aux collègues, demandes « Mot de passe oublié » ----------------------------------------

# Mot de passe oublié : au plus un e-mail par compte toutes les 15 minutes, et trois par heure.
DELAI_ENTRE_DEUX_LIENS = dt.timedelta(minutes=15)
LIENS_PAR_HEURE = 3
# Demande pas encore traitée au-delà de ce délai (minuterie arrêtée) : ignorée.
DEMANDE_VALABLE = dt.timedelta(minutes=30)


def lien_mot_de_passe(agent, oubli=False):
    """Lien pour choisir son mot de passe : invitation, valable 3 jours (par défaut), ou « mot de passe oublié »,
    valable 1 heure (`oubli`). core/jetons_mot_de_passe.py."""
    jeton = (jeton_oubli if oubli else jeton_invitation).make_token(agent)
    return settings.SENIORS_SITE_URL + reverse("accounts:choisir_mot_de_passe", args=[str(agent.uuid), jeton])


def envoyer_lien_mot_de_passe(agent, invitation):
    """Met en file l'e-mail avec le lien pour choisir son mot de passe ; renvoie l'EmailEnFile."""
    lien = LIEN
    if invitation:
        sujet = "Votre accès à Activités Seniors"
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            "Un compte vient d'être créé pour vous dans l'application Activités Seniors.\n"
            f"Pour choisir votre mot de passe, ouvrez ce lien (valable 3 jours) :\n{lien}\n\n"
            "Juste après, connectez-vous dans le même navigateur : l'application vous demandera d'installer une "
            "application d'authentification sur votre téléphone (double authentification). Faites-le dans les 3 "
            "jours ; ensuite, il faudra demander un nouveau lien à l'administration.\n"
        )
        code = INVITATION
    else:
        sujet = "Nouveau mot de passe — Activités Seniors"
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 1 heure) :\n{lien}\n\n"
            "Si vous n'avez rien demandé, ignorez ce message : votre mot de passe actuel reste valable.\n"
        )
        code = MOT_DE_PASSE
    return mettre_en_file(agent, code, sujet, corps)


def envoyer_bienvenue_externe(agent):
    """Met en file l'e-mail d'accès d'un compte qui se connecte par l'annuaire ou Microsoft ; renvoie l'EmailEnFile."""
    sujet = "Votre accès à Activités Seniors"
    mode = "le mot de passe de l'annuaire de la collectivité" if agent.mode_connexion == "ldap" else (
        "votre compte Microsoft de la collectivité"
    )
    corps = (
        f"Bonjour {agent.nom_complet},\n\n"
        f"Un compte vient d'être créé pour vous dans l'application Activités Seniors : {settings.SENIORS_SITE_URL}\n"
        f"Vous vous connecterez avec {mode}.\n"
    )
    if not agent.a_double_authentification:
        corps += (
            "\nPour votre première connexion, ouvrez ce lien (valable 3 jours, une seule fois), puis connectez-vous "
            "dans le même navigateur : l'application vous demandera d'installer une application d'authentification "
            f"sur votre téléphone (double authentification).\n{LIEN}\n"
        )
    return mettre_en_file(agent, BIENVENUE, sujet, corps)


def envoyer_lien_activation(agent, reinitialisation=False):
    """Met en file le lien d'activation de la double authentification (core/services/activation.py)."""
    sujet = "Activez la double authentification — Activités Seniors"
    debut = ("La double authentification de votre compte a été réinitialisée par l'administration.\n"
             if reinitialisation else "")
    corps = (
        f"Bonjour {agent.nom_complet},\n\n{debut}"
        "Pour installer l'application d'authentification sur votre téléphone, ouvrez ce lien (valable 3 jours, une "
        f"seule fois), puis connectez-vous dans le même navigateur :\n{LIEN}\n\n"
        "Passé ce délai, demandez un nouveau lien à l'administration.\n"
    )
    return mettre_en_file(agent, ACTIVATION, sujet, corps)


def demander_lien_oublie(agent):
    """« Mot de passe oublié » pour ce compte : met le lien en file, sauf si un lien a été demandé il y a moins de
    15 minutes ou trois fois dans l'heure. Renvoie l'EmailEnFile, ou None si la limite est atteinte."""
    # Même horloge que la date de création des e-mails de la file (cree_le).
    maintenant = timezone.now()
    with transaction.atomic():
        # Verrou sur le compte : deux demandes simultanées ne passent pas toutes les deux sous la limite.
        Agent.objects.select_for_update().filter(pk=agent.pk).first()
        recents = EmailEnFile.objects.filter(agent=agent, code=MOT_DE_PASSE,
                                             cree_le__gte=maintenant - dt.timedelta(hours=1))
        if recents.count() >= LIENS_PAR_HEURE or recents.filter(
                cree_le__gte=maintenant - DELAI_ENTRE_DEUX_LIENS).exists():
            return None
        return envoyer_lien_mot_de_passe(agent, invitation=False)


def empreinte(adresse):
    """Empreinte de l'adresse tapée (clé du serveur) : la demande en attente ne garde jamais l'adresse elle-même."""
    return salted_hmac("seniors.mot_de_passe_oublie", adresse.strip().lower(), algorithm="sha256").hexdigest()


def enregistrer_demande(adresse):
    """Page « Mot de passe oublié » : une ligne, quelle que soit l'adresse (pas de recherche du compte ici)."""
    DemandeMotDePasse.objects.create(empreinte=empreinte(adresse))


def traiter_demandes(limite=1000):
    """Minuterie d'envoi : pour chaque demande en attente, le compte local actif de cette adresse (s'il existe) reçoit
    un lien, dans les limites par compte. Renvoie le nombre de liens mis en file.

    Les demandes d'adresses sans compte sont effacées d'un coup : un afflux de demandes ne retarde pas les vraies. Une
    demande de plus de 30 minutes (minuterie arrêtée) est ignorée : la personne refera la sienne. Chaque demande est
    effacée au moment où elle est traitée."""
    DemandeMotDePasse.objects.filter(demandee_le__lt=timezone.now() - DEMANDE_VALABLE).delete()
    comptes = {empreinte(a.email): a for a in Agent.objects.filter(is_active=True, mode_connexion=ModeConnexion.LOCAL)}
    DemandeMotDePasse.objects.exclude(empreinte__in=list(comptes)).delete()
    nombre = 0
    vues = set()
    for demande in list(DemandeMotDePasse.objects.order_by("pk")[:limite]):
        with transaction.atomic():
            effacees, _ = DemandeMotDePasse.objects.filter(pk=demande.pk).delete()
            agent = comptes.get(demande.empreinte)
            if not effacees or agent is None or demande.empreinte in vues:
                continue
            vues.add(demande.empreinte)
            if demander_lien_oublie(agent) is not None:
                journal.noter(None, C.COMPTE, "mot_de_passe_oublie", "Lien de nouveau mot de passe mis en file d’envoi",
                              cible_agent=agent)
                nombre += 1
    return nombre


def avertir_compte(agent, changements, par=None, adresse=None):
    """Met dans la file d'envoi un avis à l'adresse du compte (ou à `adresse`, l'ancienne adresse quand elle vient de
    changer) : `changements`, liste de phrases (« l'adresse e-mail de votre compte a été remplacée par … »). Aucun
    lien : la personne qui n'est pas au courant prévient l'administrateur. Renvoie l'EmailEnFile, ou None."""
    if not (adresse or agent.email) or not changements:
        return None
    auteur = getattr(par, "nom_complet", "") or getattr(getattr(par, "user", None), "nom_complet", "")
    service = Parametres.charger().nom_service
    lignes = "\n".join(f"- {phrase}" for phrase in changements)
    corps = (
        f"Bonjour {agent.nom_complet},\n\n"
        f"Le {timeutils.date_heure(timeutils.now())}, sur votre compte de l'application Activités Seniors"
        + (f", {auteur} a fait ces changements" if auteur else ", ces changements ont été faits") + " :\n"
        f"{lignes}\n\n"
        "Si vous étiez au courant, vous n'avez rien à faire.\n"
        "Sinon, prévenez sans attendre l'administrateur de l'application ou votre responsable : quelqu'un pourrait "
        "essayer d'utiliser votre compte.\n\n"
        + (f"— {service}\n" if service else "")
        + "(Avis de sécurité envoyé automatiquement, sans lien.)"
    )
    return mettre_en_file(agent, AVIS_COMPTE,
                                        "Avis de sécurité : votre compte Activités Seniors a changé", corps,
                                        destinataire=adresse)
