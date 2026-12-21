"""Activation de la double authentification par un lien reçu par e-mail (AUT-01).

Le problème : la première fois, l'application faisait installer la double authentification à quiconque donnait le
bon mot de passe. Qui connaissait le mot de passe d'un compte pas encore activé (ou dont la double authentification
venait d'être réinitialisée) installait son propre téléphone avant l'agent.

La règle (comme Rendevo) : il faut AUSSI prouver l'accès à la boîte e-mail de l'agent, en ouvrant dans ce navigateur
un lien qu'il a reçu, pendant que l'activation est ouverte :
- l'activation est ouverte pour 72 heures (DUREE) à la création du compte, au renvoi du lien d'accès, à la
  réinitialisation de la double authentification, ou par les commandes du serveur (createadmin, lienmotdepasse,
  resetmfa). Passé ce délai, l'administration doit renvoyer le lien (« Renvoyer le lien d'accès ») ;
- liens qui prouvent l'accès à la boîte : le lien d'activation (e-mail « Activez la double authentification », joint
  aussi à l'e-mail d'accès d'un compte de l'annuaire ou Microsoft) et, pour un compte local, le lien pour choisir son
  mot de passe (invitation ou mot de passe oublié) ;
- le lien d'activation ne sert qu'une fois : il meurt dès que la double authentification est activée, ou quand un
  nouveau lien est envoyé, ou si le compte change (adresse, mode de connexion), et au bout de 72 heures ;
- la preuve est gardée dans la session du navigateur (SESSION_PREUVE), liée à l'état du compte : elle ne vaut plus
  rien si un nouveau lien est envoyé, si l'adresse ou le mode de connexion changent, ou après 72 heures.

À chaque activation, et à chaque réinitialisation, l'agent reçoit un e-mail d'avertissement
(core/services/emails_agents.py) ; l'activation est notée au journal avec l'adresse IP.

Ici, dans core (constat COD-06) : l'état de l'activation, son ouverture et le lien d'activation, dont ont besoin
les comptes et les e-mails aux agents. La preuve gardée dans la session du navigateur est dans accounts/activation.py.
"""

import datetime as dt
import uuid

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.urls import reverse

from core import timeutils
from core.models import Agent

DUREE = dt.timedelta(hours=72)


class JetonActivation(PasswordResetTokenGenerator):
    """Autre sel et autre calcul que le lien du mot de passe : l'un ne donne jamais l'autre. Sel fixe : déplacer le
    module ne change aucun lien déjà envoyé."""

    key_salt = "seniors.accounts.activation.JetonActivation"

    def _make_hash_value(self, agent, timestamp):
        return f"{timestamp}|{etat(agent)}|{agent.totp_confirme_le or ''}|{agent.is_active}"


jeton_activation = JetonActivation()


def etat(agent):
    """Ce qui, en changeant, rend caducs le lien d'activation et la preuve gardée dans le navigateur."""
    ouverte = agent.activation_ouverte_le.isoformat() if agent.activation_ouverte_le else ""
    return "|".join([str(agent.pk), agent.email.lower(), agent.mode_connexion, agent.identifiant_externe, ouverte])


def ouvrir(agent):
    """Ouvre l'activation pour 72 heures (et rend inutilisables les liens d'activation envoyés avant)."""
    agent.activation_ouverte_le = timeutils.now()
    Agent.objects.filter(pk=agent.pk).update(activation_ouverte_le=agent.activation_ouverte_le)


def limite(agent):
    return agent.activation_ouverte_le + DUREE if agent.activation_ouverte_le else None


def ouverte(agent):
    fin = limite(agent)
    return fin is not None and timeutils.now() <= fin


def lien(agent):
    jeton = jeton_activation.make_token(agent)
    return settings.SENIORS_SITE_URL + reverse("accounts:activer", args=[str(agent.uuid), jeton])


def agent_du_lien(uid, jeton):
    """Compte du lien d'activation, s'il est encore valable (sinon None)."""
    try:
        uuid.UUID(uid)
    except ValueError:
        return None
    agent = Agent.objects.filter(uuid=uid, is_active=True).first()
    if agent is None or agent.a_double_authentification or not ouverte(agent):
        return None
    return agent if jeton_activation.check_token(agent, jeton) else None
