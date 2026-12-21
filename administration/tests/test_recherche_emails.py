"""Recherche dans le suivi des e-mails (audit du 21 décembre 2026, constat DRO-11) : chercher une adresse exacte ne
doit pas dire à qui elle appartient, sauf à qui voit toutes les coordonnées."""

import datetime as dt

from django.test import Client

from core.models import Niveau
from core.services import emails
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent, creer_participant, creer_seance


class Dro11RechercheSurLAdresse(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", nom="Durand", email="marie@exemple.fr")
        emails.prevenir(self.marie, creer_seance(date=dt.date(2026, 11, 12)), "seance_modifiee")

    def chercher(self, acces):
        client = Client()
        connecter(client, creer_agent("agent", participants=Niveau.LECTURE, acces_coordonnees=acces))
        return client.get("/administration/e-mails-envoyes/", {"q": "marie@exemple.fr"}).content.decode()

    def test_dro11_sans_acces_a_toutes_les_coordonnees_l_adresse_ne_trouve_personne(self):
        for acces in ("aucune", "secteurs"):
            with self.subTest(acces=acces):
                self.assertNotIn("Marie Durand", self.chercher(acces))

    def test_dro11_avec_acces_a_toutes_les_coordonnees_la_recherche_reste_possible(self):
        self.assertIn("Marie Durand", self.chercher("toutes"))
