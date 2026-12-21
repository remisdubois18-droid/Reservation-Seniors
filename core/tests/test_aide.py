"""Aide en ligne : les guides du dépôt (docs/utilisateur) affichés dans l'application, réservés aux agents connectés."""

from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from core import aide
from core.tests.fabriques import connecter, creer_agent
from core.tests.test_presentation import NOTES_DE_TRAVAIL


class RenduDesGuides(SimpleTestCase):
    def test_le_texte_est_echappe(self):
        html, _ = aide.rendre("## Titre <b>\n\nUn <script>alert(1)</script> **gras** et `<code>`.")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<strong>gras</strong>", html)
        self.assertIn("<code>&lt;code&gt;</code>", html)
        self.assertIn("&lt;b&gt;", html)

    def test_listes_imbriquees_et_tableau(self):
        html, sommaire = aide.rendre(
            "## A\n\n- un\n  suite\n  - sous un\n  - sous deux\n- deux\n\n1. x\n2. y\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
        self.assertIn("<li>un suite<ul><li>sous un</li><li>sous deux</li></ul></li>", html)
        self.assertIn("<ol><li>x</li><li>y</li></ol>", html)
        self.assertIn('<th scope="col">a</th>', html)
        self.assertIn("<td>2</td>", html)
        self.assertEqual(sommaire, [("a", "A")])

    def test_un_lien_hors_guide_n_est_pas_garde(self):
        html, _ = aide.rendre("Voir [ici](https://exemple.fr/x) et [la fiche](fiche-intervenant.md).")
        self.assertNotIn("exemple.fr", html)
        self.assertIn('href="/aide/intervenant/"', html)


class PagesDeLAide(TestCase):
    def test_chaque_guide_se_construit(self):
        for page in aide.PAGES:
            with self.subTest(page=page.slug):
                contenu, sommaire = aide.rendre(aide.markdown_de_la_page(page))
                self.assertGreater(len(contenu), 500)
                self.assertTrue(sommaire or page.slug == "intervenant")

    def test_les_pages_s_affichent_sans_note_de_travail(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        for page in [None, *aide.PAGES]:
            with self.subTest(page=page and page.slug):
                url = reverse("core:aide") if page is None else reverse("core:aide_page", args=[page.slug])
                reponse = client.get(url)
                self.assertEqual(reponse.status_code, 200)
                self.assertNotRegex(reponse.content.decode(), NOTES_DE_TRAVAIL)

    def test_page_inconnue(self):
        client = Client()
        connecter(client, creer_agent())
        self.assertEqual(client.get("/aide/n-importe-quoi/").status_code, 404)

    def test_reservee_aux_agents_connectes(self):
        for url in ("/aide/", "/aide/agent/", "/aide/intervenant/"):
            with self.subTest(url=url):
                reponse = Client().get(url)
                self.assertEqual(reponse.status_code, 302)
                self.assertIn("/connexion/", reponse["Location"])

    def test_lien_aide_dans_le_menu_de_chaque_profil(self):
        for profil in ("administrateur", "agent", "gestionnaire", "animateur", "dpo"):
            with self.subTest(profil=profil):
                client = Client()
                connecter(client, creer_agent(profil))
                menu = client.get(reverse("core:aide")).content.decode()
                self.assertIn('href="/aide/" title="Aide" aria-label="Aide"', menu)
                self.assertIn("<span>Aide</span>", menu)
