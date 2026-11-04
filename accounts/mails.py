"""E-mails aux agents (invitation, mot de passe oublié) : envoyés tout de suite, sans file d'attente."""

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.urls import reverse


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
    send_mail(sujet, corps, None, [agent.email], fail_silently=True)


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
    send_mail(sujet, corps, None, [agent.email], fail_silently=True)
