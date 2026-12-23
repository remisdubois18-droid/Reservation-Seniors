"""Écrans présentables : ni nom de personne en pied de page, ni notes de travail (points ouverts, règles à
trancher) dans les pages de l'application."""

import datetime as dt
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from core.models import ModeleDroits
from core.services import pointage
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)
from core.tests.test_relais import bash

NOTES_DE_TRAVAIL = re.compile(
    r"\b(PO|RG)-\d+|[Pp]oint (encore )?ouvert|points ouverts|à trancher|provisoire|métier|encore à créer|"
    r"tout le monde voit tout|Réservé aux agents"
)


class PiedDePage(TestCase):
    @override_settings(SENIORS_LICENSEE_NAME="Ville de Montluçon")
    def test_collectivite_seulement_sans_la_version(self):
        # Audit du 21 décembre 2026 (PUB-07) : la page de connexion ne dit pas quelle version tourne.
        page = Client().get(reverse("accounts:login")).content.decode()
        pied = re.search(r'<footer class="pied">(.*?)</footer>', page, re.S).group(1)
        self.assertEqual(pied, "Usage interne · Activités Seniors · Ville de Montluçon · "
                               '<a href="/accessibilite/">Accessibilité : non conforme</a>')
        self.assertNotIn(settings.SENIORS_VERSION, page)


class SansNotesDeTravail(TestCase):
    def test_connexion(self):
        page = Client().get(reverse("accounts:login")).content.decode()
        self.assertNotRegex(page, NOTES_DE_TRAVAIL)

    def test_pages_de_l_administration(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        for nom in ("accueil", "parametres", "conservation", "consultations", "journal", "emails", "email_lien",
                    "ajouter_collegue", "modeles"):
            with self.subTest(page=nom):
                page = client.get(reverse(f"administration:{nom}"))
                self.assertEqual(page.status_code, 200)
                self.assertNotRegex(page.content.decode(), NOTES_DE_TRAVAIL)

    def test_description_du_role_agent(self):
        self.assertEqual(
            ModeleDroits.objects.get(code="agent").description,
            "Pour les agents du Service Seniors : séances, inscriptions, fiches, statistiques, activités, et "
            "comptes des collègues (sauf administrateurs, DPO et responsables). Ne règle ni les paramètres, ni les "
            "textes des e-mails.",
        )


class ReglageAbandonne(TestCase):
    """Le nom de l'auteur sort de seniors.env, mais le réglage reste vide : une version d'avant 1.0.0 remise en
    service (retour arrière) prendrait sinon son nom par défaut et l'afficherait en pied de page."""

    VIDE = "# Laissé vide exprès : une version d'avant 1.0.0 remise en service n'affiche ainsi aucun nom.\nSENIORS_AUTHOR_NAME=\n"

    def regler(self, contenu):
        """Contenu de seniors.env après deux passages (le second ne doit rien changer)."""
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier, "seniors.env")
            fichier.write_text(contenu, encoding="utf-8")
            bash('retirer_reglages_abandonnes "$1"; retirer_reglages_abandonnes "$1"', str(fichier))
            return fichier.read_text(encoding="utf-8")

    def test_nom_de_l_auteur_retire_de_la_configuration(self):
        sortie = self.regler(
            "A=1\n# Titulaire des droits et collectivité bénéficiaire de la licence (affichés en pied de page).\n"
            "SENIORS_AUTHOR_NAME=X Y\nSENIORS_LICENSEE_NAME=Ville\n"
        )
        self.assertEqual(
            sortie, "A=1\n# Collectivité, affichée en pied de page.\nSENIORS_LICENSEE_NAME=Ville\n" + self.VIDE
        )

    def test_reglage_absent_ajoute_vide(self):
        self.assertEqual(self.regler("A=1\nB=2"), "A=1\nB=2\n" + self.VIDE)

    def test_deja_vide_rien_ne_change(self):
        self.assertEqual(self.regler("A=1\nSENIORS_AUTHOR_NAME=\nB=2\n"), "A=1\nSENIORS_AUTHOR_NAME=\nB=2\n")

    def test_fichier_absent(self):
        self.assertEqual(bash("retirer_reglages_abandonnes /fichier/absent; echo fini"), "fini\n")


class VersionEnPiedDePage(TestAvecHeure):
    """Le numéro de la feuille de pointage ne remplace pas la version de l'application en pied de page."""

    def test_correction_du_pointage(self):
        agent = creer_agent("administrateur")
        client = Client()
        connecter(client, agent)
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 10), debut=(9, 30), fin=(10, 30))
        inscrire_direct(creer_participant(), seance)
        pointage.valider(agent, seance, {})
        page = client.get(reverse("accueil:pointage", args=[seance.uuid]) + "?corriger=1")
        self.assertContains(page, "Enregistrer la correction")
        self.assertContains(page, f"Activités Seniors {settings.SENIORS_VERSION} · <a href=\"/accessibilite/\">")
        self.assertContains(page, '<input type="hidden" name="version" value="1">')
