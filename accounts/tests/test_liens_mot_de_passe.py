"""Audit du 21 décembre 2026, AUT-06 : lien « mot de passe oublié » valable 1 heure, invitation 3 jours.

Deux générateurs de jetons (accounts/jetons.py) : un lien « mot de passe oublié » ne passe jamais pour une invitation.
Les autres protections du lien sont vérifiées ailleurs : jamais gardé ni journalisé (test_emails_agents,
test_lien_fabrique_a_l_envoi_et_jamais_garde), un lien par compte toutes les 15 minutes et trois par heure
(test_un_lien_par_compte_toutes_les_15_minutes_et_trois_par_heure), hors des journaux de nginx (test_nginx_limites).
"""

import datetime as dt
import re
from unittest import mock

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.test import Client, TestCase

from accounts.mails import lien_mot_de_passe
from accounts.tests.test_emails_agents import demander, envoyer_la_file
from core.tests.fabriques import creer_agent

LIEN = re.compile(r"https?://\S+(/connexion/mot-de-passe/\S+/)")
DEPART = dt.datetime(2026, 11, 10, 9, 40)  # noqa: DTZ001 — même horloge naïve que le générateur de Django


def a(instant):
    """Horloge des jetons figée à `instant`."""
    return mock.patch.object(PasswordResetTokenGenerator, "_now", return_value=instant)


class DureeDesLiens(TestCase):
    def setUp(self):
        self.agent = creer_agent(email="connu@exemple.fr")

    def _ouvre(self, chemin, instant):
        with a(instant):
            return Client().get(chemin).status_code

    def _lien_oublie_recu(self):
        with a(DEPART):
            demander("connu@exemple.fr")
            envoyer_la_file()
        corps = mail.outbox[-1].body
        self.assertIn("valable 1 heure", corps)
        return LIEN.search(corps).group(1)

    def test_aut06_lien_oublie_valable_une_heure(self):
        chemin = self._lien_oublie_recu()
        self.assertEqual(self._ouvre(chemin, DEPART + dt.timedelta(minutes=59)), 200)
        self.assertEqual(self._ouvre(chemin, DEPART + dt.timedelta(minutes=61)), 400)
        self.assertEqual(self._ouvre(chemin, DEPART + dt.timedelta(days=2)), 400)

    def test_aut06_invitation_valable_trois_jours(self):
        self.agent.set_unusable_password()
        self.agent.save()
        with a(DEPART):
            chemin = lien_mot_de_passe(self.agent).replace("http://localhost:8000", "")
        self.assertEqual(self._ouvre(chemin, DEPART + dt.timedelta(hours=71)), 200)
        self.assertEqual(self._ouvre(chemin, DEPART + dt.timedelta(hours=73)), 400)

    def test_aut06_lien_oublie_ne_passe_pas_pour_une_invitation(self):
        from accounts.jetons import jeton_invitation, jeton_oubli

        with a(DEPART):
            jeton = jeton_oubli.make_token(self.agent)
        with a(DEPART + dt.timedelta(hours=2)):
            self.assertFalse(jeton_invitation.check_token(self.agent, jeton))
            self.assertFalse(jeton_oubli.check_token(self.agent, jeton))
        with a(DEPART + dt.timedelta(minutes=5)):
            self.assertTrue(jeton_oubli.check_token(self.agent, jeton))
            self.assertFalse(jeton_invitation.check_token(self.agent, jeton))

    def test_aut06_invitation_deja_envoyee_reste_valable(self):
        """Les invitations envoyées avant la mise à jour (générateur de Django) restent valables jusqu'à leur terme."""
        from django.contrib.auth.tokens import default_token_generator

        from accounts.jetons import jeton_valable

        with a(DEPART):
            jeton = default_token_generator.make_token(self.agent)
        with a(DEPART + dt.timedelta(days=2)):
            self.assertTrue(jeton_valable(self.agent, jeton))

    def test_aut06_textes(self):
        from accounts.mails import envoyer_lien_mot_de_passe

        self.assertIn("valable 3 jours", envoyer_lien_mot_de_passe(self.agent, invitation=True).corps)
        self.assertIn("valable 1 heure", envoyer_lien_mot_de_passe(self.agent, invitation=False).corps)
        page = Client().post("/connexion/mot-de-passe-oublie/", {"email": "connu@exemple.fr"})
        self.assertContains(page, "lien valable 1 heure")
