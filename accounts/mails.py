"""E-mails aux agents (invitation, mot de passe oublié) : envoyés tout de suite, sans file d'attente.

Le lien qu'ils contiennent ouvre le compte : ils ne sont jamais gardés en base. Un échec est noté au journal (sans le
lien) et renvoyé à l'appelant, qui le signale à l'écran.
"""

import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.urls import reverse

from core import journal
from core.journal import C

logger = logging.getLogger("seniors.emails")


def lien_mot_de_passe(agent):
    jeton = default_token_generator.make_token(agent)
    return settings.SENIORS_SITE_URL + reverse("accounts:choisir_mot_de_passe", args=[str(agent.uuid), jeton])


def envoyer_lien_mot_de_passe(agent, invitation):
    lien = lien_mot_de_passe(agent)
    if invitation:
        sujet = "Votre accès à Activités Seniors"
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            "Un compte vient d'être créé pour vous dans l'application Activités Seniors.\n"
            f"Pour choisir votre mot de passe, ouvrez ce lien (valable 3 jours) :\n{lien}\n\n"
            "À la première connexion, l'application vous demandera d'installer une application "
            "d'authentification sur votre téléphone (double authentification).\n"
        )
    else:
        sujet = "Nouveau mot de passe — Activités Seniors"
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 3 jours) :\n{lien}\n\n"
            "Si vous n'avez rien demandé, ignorez ce message : votre mot de passe actuel reste valable.\n"
        )
    return _envoyer(agent, sujet, corps)


def envoyer_bienvenue_externe(agent):
    sujet = "Votre accès à Activités Seniors"
    mode = "le mot de passe de l'annuaire de la collectivité" if agent.mode_connexion == "ldap" else (
        "votre compte Microsoft de la collectivité"
    )
    corps = (
        f"Bonjour {agent.nom_complet},\n\n"
        f"Un compte vient d'être créé pour vous dans l'application Activités Seniors : {settings.SENIORS_SITE_URL}\n"
        f"Vous vous connecterez avec {mode}.\n"
    )
    return _envoyer(agent, sujet, corps)


def _envoyer(agent, sujet, corps):
    """Renvoie True si la messagerie a accepté l'e-mail."""
    from core.services.emails import explication_erreur, resume_erreur

    try:
        send_mail(sujet, corps, None, [agent.email], fail_silently=False)
    except Exception as erreur:  # noqa: BLE001 — messagerie injoignable, refus…
        resume = resume_erreur(erreur)
        logger.warning("E-mail « %s » à un agent non envoyé : %s", sujet, resume)
        journal.noter(None, C.EMAIL, "email_agent_non_envoye",
                      f"E-mail « {sujet} » non envoyé : {explication_erreur(resume)[1]}", cible_agent=agent)
        return False
    return True
