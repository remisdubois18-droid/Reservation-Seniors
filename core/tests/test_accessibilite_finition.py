"""Accessibilité de finition (ACC-09 à ACC-12) : listes en vraies listes, un seul titre de niveau 1 sur la fiche,
fenêtre de confirmation reliée à son texte, retours à la ligne sous 480 px."""

import re
from pathlib import Path

from django.conf import settings
from django.test import Client
from django.urls import reverse

from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
)

CSS = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "seniors.css").read_text(encoding="utf8")


class StructureDesPages(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_seances_du_jour_en_liste_avec_titres(self):
        creer_seance(creer_activite("Gym douce"), date=self.maintenant.date())
        page = self.client.get(reverse("accueil:jour"), follow=True).content.decode()
        self.assertRegex(page, r'<ul class="rows" id="seances-du-jour">\s*<li class="lrow jour-ligne">')
        self.assertIn('<h3 class="t1">Gym douce</h3>', page)

    def test_liste_des_participants_en_liste_et_un_seul_h1_sur_la_fiche(self):
        participant = creer_participant("Martin", "Jeanne")
        liste = self.client.get(reverse("participants:liste")).content.decode()
        self.assertRegex(liste, r'<div id="liste-fiches">\s*<ul class="md-list">')
        self.assertRegex(liste, r'<li><a class="md-item[^"]*" href="/participants/fiche/')
        page = self.client.get(reverse("participants:fiche", args=[participant.uuid])).content.decode()
        self.assertEqual(len(re.findall(r"<h1[ >]", page)), 1)
        self.assertNotIn('<ul class="md-list">', page)  # la fiche s'ouvre sans la liste (MET-04)

    def test_fenetre_de_confirmation_reliee_a_son_texte(self):
        page = self.client.get(reverse("accueil:jour"), follow=True).content.decode()
        self.assertIn('aria-describedby="confirmation-texte"', page)
        self.assertIn('id="confirmation-texte"', page)

    def test_feuille_de_style(self):
        self.assertIn("ul.rows,ul.pt-list,ul.md-list,ul.hist{list-style:none", CSS)
        self.assertIn("@media (max-width:480px){.g4,.g3,.chiffres{grid-template-columns:1fr}}", CSS)
        self.assertIn("overflow-x:clip", CSS)
        self.assertNotIn("overflow-x:hidden", CSS)
