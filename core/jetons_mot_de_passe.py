"""Jetons des liens « choisir son mot de passe » (audit du 21 décembre 2026, AUT-06) : deux générateurs.

Dans core (constat COD-06), à côté des jetons des liens personnels (core/jetons.py) : les e-mails aux agents
(core/services/emails_agents.py) fabriquent ces liens sans dépendre de l'application accounts. Les sels sont fixes : déplacer le module ne change aucun lien déjà envoyé.

- Invitation d'un nouveau collègue (et lien donné par l'administrateur sur le serveur : createadmin,
  lienmotdepasse) : 3 jours. Même sel que le générateur de Django utilisé jusqu'ici : les invitations déjà envoyées
  restent valables jusqu'à leur terme.
- « Mot de passe oublié » : 1 heure, sel propre. Un lien de ce genre ne passe jamais pour une invitation.

Les deux meurent dès que le mot de passe change (empreinte du mot de passe dans le jeton) ou à la première
connexion (date de dernière connexion).
"""

import datetime as dt

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.http import base36_to_int

DUREE_INVITATION = dt.timedelta(days=3)
DUREE_OUBLI = dt.timedelta(hours=1)


class _Jeton(PasswordResetTokenGenerator):
    """Durée de validité propre au générateur (PASSWORD_RESET_TIMEOUT de Django, 3 jours par défaut, reste un
    plafond commun)."""

    duree = DUREE_INVITATION

    def check_token(self, user, token):
        if not super().check_token(user, token):
            return False
        emis = base36_to_int(token.split("-")[0])
        return self._num_seconds(self._now()) - emis <= self.duree.total_seconds()


class JetonInvitation(_Jeton):
    duree = DUREE_INVITATION


class JetonOubli(_Jeton):
    key_salt = "seniors.accounts.jetons.JetonOubli"
    duree = DUREE_OUBLI


jeton_invitation = JetonInvitation()
jeton_oubli = JetonOubli()


def jeton_valable(agent, jeton):
    """Vrai si `jeton` est un lien valable pour `agent` : invitation (3 jours) ou « mot de passe oublié » (1 heure)."""
    return jeton_oubli.check_token(agent, jeton) or jeton_invitation.check_token(agent, jeton)
