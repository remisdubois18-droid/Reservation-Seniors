"""E-mails aux agents (invitation, mot de passe oublié, accès par l'annuaire ou Microsoft) : mis dans la file d'envoi.

Rien ne part pendant la requête (core/services/emails_agents.py) : la minuterie seniors-emails les envoie dans la
minute, avec les nouvelles tentatives et le suivi de l'administration. Le lien pour choisir son mot de passe n'est
jamais gardé : la file garde le texte avec un repère, le lien est fabriqué au moment de l'envoi.

« Mot de passe oublié » : la page n'enregistre que l'empreinte de l'adresse tapée (DemandeMotDePasse), sans chercher
le compte : même travail, donc même temps de réponse, que l'adresse soit celle d'un compte ou non. La minuterie
d'envoi traite ces demandes (traiter_demandes) : compte, limites, mise en file.

Avis de sécurité sur un compte (audit du 21 décembre 2026, DRO-02) : changement d'adresse e-mail, de mode de
connexion, réinitialisation de la double authentification. Sans lien, par la même file, à l'adresse du compte (à
l'ancienne adresse quand elle vient de changer).
"""

import datetime as dt

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from accounts.jetons import jeton_invitation, jeton_oubli
from core import journal, timeutils
from core.journal import C
from core.models import Agent, DemandeMotDePasse, EmailEnFile, ModeConnexion
from core.services import emails_agents

# Mot de passe oublié : au plus un e-mail par compte toutes les 15 minutes, et trois par heure.
DELAI_ENTRE_DEUX_LIENS = dt.timedelta(minutes=15)
LIENS_PAR_HEURE = 3
# Demande pas encore traitée au-delà de ce délai (minuterie arrêtée) : ignorée.
DEMANDE_VALABLE = dt.timedelta(minutes=30)


def lien_mot_de_passe(agent, oubli=False):
    """Lien pour choisir son mot de passe : invitation, valable 3 jours (par défaut), ou « mot de passe oublié »,
    valable 1 heure (`oubli`). accounts/jetons.py."""
    jeton = (jeton_oubli if oubli else jeton_invitation).make_token(agent)
    return settings.SENIORS_SITE_URL + reverse("accounts:choisir_mot_de_passe", args=[str(agent.uuid), jeton])


def envoyer_lien_mot_de_passe(agent, invitation):
    """Met en file l'e-mail avec le lien pour choisir son mot de passe ; renvoie l'EmailEnFile."""
    lien = emails_agents.LIEN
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
        code = emails_agents.INVITATION
    else:
        sujet = "Nouveau mot de passe — Activités Seniors"
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 1 heure) :\n{lien}\n\n"
            "Si vous n'avez rien demandé, ignorez ce message : votre mot de passe actuel reste valable.\n"
        )
        code = emails_agents.MOT_DE_PASSE
    return emails_agents.mettre_en_file(agent, code, sujet, corps)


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
            f"sur votre téléphone (double authentification).\n{emails_agents.LIEN}\n"
        )
    return emails_agents.mettre_en_file(agent, emails_agents.BIENVENUE, sujet, corps)


def envoyer_lien_activation(agent, reinitialisation=False):
    """Met en file le lien d'activation de la double authentification (accounts/activation.py)."""
    sujet = "Activez la double authentification — Activités Seniors"
    debut = ("La double authentification de votre compte a été réinitialisée par l'administration.\n"
             if reinitialisation else "")
    corps = (
        f"Bonjour {agent.nom_complet},\n\n{debut}"
        "Pour installer l'application d'authentification sur votre téléphone, ouvrez ce lien (valable 3 jours, une "
        f"seule fois), puis connectez-vous dans le même navigateur :\n{emails_agents.LIEN}\n\n"
        "Passé ce délai, demandez un nouveau lien à l'administration.\n"
    )
    return emails_agents.mettre_en_file(agent, emails_agents.ACTIVATION, sujet, corps)


def demander_lien_oublie(agent):
    """« Mot de passe oublié » pour ce compte : met le lien en file, sauf si un lien a été demandé il y a moins de
    15 minutes ou trois fois dans l'heure. Renvoie l'EmailEnFile, ou None si la limite est atteinte."""
    # Même horloge que la date de création des e-mails de la file (cree_le).
    maintenant = timezone.now()
    with transaction.atomic():
        # Verrou sur le compte : deux demandes simultanées ne passent pas toutes les deux sous la limite.
        Agent.objects.select_for_update().filter(pk=agent.pk).first()
        recents = EmailEnFile.objects.filter(agent=agent, code=emails_agents.MOT_DE_PASSE,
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
    from core.models import Parametres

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
    return emails_agents.mettre_en_file(agent, emails_agents.AVIS_COMPTE,
                                        "Avis de sécurité : votre compte Activités Seniors a changé", corps,
                                        destinataire=adresse)
