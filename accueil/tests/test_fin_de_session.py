"""Écran laissé ouvert après la fin de la session (audit du 21 décembre 2026, constat DRO-12).

Le serveur donne à la page la limite d'inactivité (attribut data-limite) et le script commun
core/static/core/fin-de-session.js masque la page derrière « Session terminée » au-delà. Le comportement dans le
navigateur est vérifié par e2e/fin_de_session.js (Playwright).
"""

import datetime as dt

from django.contrib.staticfiles import finders
from django.test import Client

from core.models import Parametres
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

SCRIPT = "core/fin-de-session.js"


class Dro12LimiteDonneeALaPage(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent())
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 10), debut=(9, 30),
                                   fin=(10, 30))
        inscrire_direct(creer_participant(prenom="Marie", nom="Colin"), self.seance)

    def test_dro12_ecran_de_pointage_et_page_hors_connexion_recoivent_la_limite(self):
        Parametres.objects.filter(pk=1).update(inactivite_minutes=20)
        for adresse in (f"/accueil/pointage/{self.seance.uuid}/", "/accueil/hors-connexion/", "/accueil/"):
            with self.subTest(adresse=adresse):
                page = self.client.get(adresse).content.decode()
                self.assertIn('data-limite="1200"', page)
                self.assertIn(SCRIPT, page)

    def test_dro12_rien_sur_une_page_sans_connexion(self):
        page = Client().get("/accessibilite/").content.decode()
        self.assertNotIn("data-limite", page)
        self.assertNotIn(SCRIPT, page)

    def test_dro12_script_commun_garde_pour_le_hors_connexion(self):
        self.assertIsNotNone(finders.find(SCRIPT))
        self.assertIn("fin-de-session", self.client.get("/sw.js").content.decode())
