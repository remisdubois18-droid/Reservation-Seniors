"""Déclaration d'accessibilité (ACC-01), noms du menu sur tablette (ACC-02) et coordonnées du service sur les pages
publiques et dans les e-mails (DES-02)."""

import datetime as dt
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from core.models import Parametres
from core.services import emails
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
)

CSS = Path(settings.BASE_DIR) / "core" / "static" / "core" / "seniors.css"


def regler(**valeurs):
    Parametres.charger()
    Parametres.objects.filter(pk=1).update(**valeurs)


class DeclarationAccessibilite(TestCase):
    def test_page_publique_non_conforme_sans_audit(self):
        page = Client().get(reverse("accessibilite"))
        self.assertEqual(page.status_code, 200)
        texte = page.content.decode()
        self.assertIn("<strong>non conforme</strong>", texte)
        self.assertIn("seront publiés sur cette page après l’audit", texte)
        self.assertIn("Défenseur des droits", texte)
        self.assertIn("formulaire.defenseurdesdroits.fr", texte)
        # Rien d'inventé ni de vide : sans date, sans schéma, sans contact, ces éléments ne sont pas affichés.
        self.assertNotIn("Cette déclaration a été établie", texte)
        self.assertNotIn("Schéma pluriannuel", texte)
        self.assertNotIn("mailto:", texte)
        self.assertNotIn("tel:", texte)

    def test_reglages_de_l_administrateur_affiches(self):
        regler(
            accessibilite_etat="partiel", accessibilite_date=dt.date(2027, 3, 4),
            accessibilite_resultats="Taux de conformité : 80 %.", accessibilite_contact="access@exemple.fr",
            accessibilite_schema_url="https://www.exemple.fr/schema", telephone_service="04 70 00 00 00",
        )
        texte = Client().get(reverse("accessibilite")).content.decode()
        self.assertIn("<strong>partiellement conforme</strong>", texte)
        self.assertIn("4 mars 2027", texte)
        self.assertIn("Taux de conformité : 80 %.", texte)
        self.assertIn('href="mailto:access@exemple.fr"', texte)
        self.assertIn('href="https://www.exemple.fr/schema"', texte)
        self.assertIn('href="tel:0470000000"', texte)

    def test_lien_en_pied_des_pages_publiques_et_agents(self):
        regler(accessibilite_etat="total")
        client = Client()
        for adresse in (reverse("accounts:login"), reverse("confidentialite"), reverse("accessibilite")):
            with self.subTest(page=adresse):
                pied = re.search(r'<footer class="pied[^"]*">(.*?)</footer>', client.get(adresse).content.decode(),
                                 re.S).group(1)
                self.assertIn(f'href="{reverse("accessibilite")}">Accessibilité : totalement conforme</a>', pied)
        connecter(client, creer_agent("administrateur"))
        page = client.get(reverse("accueil:jour"), follow=True).content.decode()
        self.assertIn("Accessibilité : totalement conforme", page)

    def test_reglable_dans_les_parametres(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(reverse("administration:parametres")).content.decode()
        for champ in ("accessibilite_etat", "accessibilite_date", "accessibilite_resultats", "accessibilite_contact",
                      "accessibilite_schema_url", "accessibilite_plan_url", "telephone_service", "horaires_service",
                      "adresse_postale_service"):
            self.assertIn(f'name="{champ}"', page)


class MenuSurTablette(TestCase):
    """ACC-02 : à 900 px et moins, les libellés du menu et de « Quitter » ne s'affichent plus ; chaque lien doit
    garder un nom lu par le lecteur d'écran."""

    def setUp(self):
        self.client = Client()
        self.agent = creer_agent("administrateur")
        connecter(self.client, self.agent)
        self.page = self.client.get(reverse("accueil:jour"), follow=True).content.decode()

    def test_chaque_lien_du_menu_garde_son_nom(self):
        menu = re.search(r'<nav class="app-nav"[^>]*>(.*?)</nav>', self.page, re.S).group(1)
        liens = re.findall(r'<a [^>]*title="([^"]+)"[^>]*>.*?<span>([^<]+)</span></a>', menu, re.S)
        self.assertTrue(liens)
        for titre, libelle in liens:
            self.assertEqual(titre, libelle)

    def test_compte_et_quitter_nommes(self):
        nom = self.agent.nom_complet
        # Le nom accessible reprend le texte visible (initiales, nom, profil), puis ajoute la destination.
        self.assertIn(f'aria-label="{self.agent.initiales} {nom} {self.agent.libelle_profil}, mon compte"', self.page)
        self.assertRegex(self.page, r'<button [^>]*title="Quitter"[^>]*>.*?<span class="hide-sm">Quitter</span>')

    def test_libelles_masques_a_l_ecran_mais_lus(self):
        css = CSS.read_text()
        regle = re.search(r"@media \(max-width:900px\)\{\.app-nav a span,\.hide-sm\{([^}]*)\}", css)
        self.assertIsNotNone(regle)
        self.assertNotIn("display:none", regle.group(1))
        self.assertIn("clip:rect(0,0,0,0)", regle.group(1))


class CoordonneesDuService(TestAvecHeure):
    def test_rien_d_affiche_tant_que_rien_n_est_renseigne(self):
        texte = Client().get(reverse("confidentialite")).content.decode()
        self.assertNotIn("contact-service", texte)
        self.assertNotIn("tel:", texte)

    def test_telephone_en_gros_sur_les_pages_publiques(self):
        regler(telephone_service="04 70 11 22 33", horaires_service="Du lundi au vendredi, 9 h – 12 h",
               adresse_postale_service="Maison des Aînés\n12 rue des Lilas")
        participant = creer_participant(email="marie@exemple.fr")
        jeton = emails.jeton_annulation(participant)
        for adresse in (reverse("confidentialite"), reverse("accessibilite"), f"/annuler/{jeton}/"):
            with self.subTest(page=adresse):
                texte = Client().get(adresse).content.decode()
                self.assertIn('class="contact-tel"><a href="tel:0470112233">', texte)
                self.assertIn("Du lundi au vendredi, 9 h – 12 h", texte)
                self.assertIn("Maison des Aînés<br>12 rue des Lilas", texte)

    def test_telephone_dans_les_emails(self):
        regler(telephone_service="04 70 11 22 33", horaires_service="9 h – 12 h")
        participant = creer_participant(prenom="Marie", email="marie@exemple.fr")
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        donnees = emails.valeurs(participant, seance)
        self.assertEqual(donnees["telephone_service"], "04 70 11 22 33")
        self.assertEqual(emails.remplacer("Appelez le {telephone_service}.", donnees), "Appelez le 04 70 11 22 33.")
        message = emails.prevenir(participant, seance, "seance_modifiee")
        self.assertIn("Pour joindre le Service Seniors :\nTéléphone : 04 70 11 22 33\nHoraires : 9 h – 12 h",
                      message.corps)

    def test_pied_des_emails_sans_coordonnees(self):
        self.assertNotIn("Pour joindre", emails.pied_donnees())

    def test_lien_tel_international(self):
        self.assertEqual(Parametres(telephone_service="+33 4 70 11 22 33").telephone_lien, "+33470112233")
