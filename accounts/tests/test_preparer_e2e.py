"""Commande preparer_e2e (constat COD-05) : les tests de bout en bout préparent eux-mêmes leurs données et leurs
sessions, par une vraie connexion (mot de passe, puis code), et seulement sur une copie locale."""

import io
import os
import tempfile

from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings

from core.models import Agent, FeuillePointage, Inscription, Seance
from core.services import pointage


class PreparerE2E(TestCase):
    def lancer(self, *arguments):
        sortie = io.StringIO()
        call_command("preparer_e2e", *arguments, stdout=sortie)
        return sortie.getvalue()

    def test_cod05_seances_du_jour_et_sessions_ouvertes_par_connexion(self):
        texte = self.lancer("--sessions", "3")
        lignes = dict(ligne.split("=", 1) for ligne in texte.splitlines() if ligne.startswith("SENIORS_SESSION"))
        self.assertEqual(set(lignes), {"SENIORS_SESSION", "SENIORS_SESSION_2", "SENIORS_SESSION_3"})
        self.assertEqual(len(set(lignes.values())), 3)
        for valeur in lignes.values():
            client = Client()
            client.cookies["seniors_session"] = valeur
            self.assertEqual(client.get("/accueil/").status_code, 200)
        agent = Agent.objects.get(email="e2e-admin@exemple.invalid")
        self.assertTrue(agent.a_double_authentification)
        seances = Seance.objects.filter(activite__nom__startswith="E2E ")
        self.assertEqual(seances.count(), 2)
        for seance in seances:
            self.assertTrue(pointage.ouvert(seance))
            self.assertFalse(FeuillePointage.objects.filter(seance=seance).exists())
            self.assertEqual(seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).count(), 3)
        self.assertNotIn("E2e-", texte)  # le mot de passe n'est jamais affiché

    def test_cod05_relancee_elle_refait_ses_seances(self):
        self.lancer("--sessions", "1")
        self.lancer("--sessions", "1")
        self.assertEqual(Seance.objects.filter(activite__nom__startswith="E2E ").count(), 2)

    def test_cod05_fichier_d_environnement_reserve_au_compte(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "env")
            self.lancer("--env-fichier", chemin)
            self.assertEqual(os.stat(chemin).st_mode & 0o777, 0o600)
            with open(chemin, encoding="utf-8") as fichier:
                self.assertEqual([ligne.split("=")[0] for ligne in fichier],
                                 ["SENIORS_SESSION", "SENIORS_SESSION_2", "SENIORS_SEANCE"])

    def test_cod05_refusee_hors_copie_locale(self):
        from django.conf import settings

        def base(**valeurs):
            return {"DATABASES": {"default": {**settings.DATABASES["default"], **valeurs}}}

        for nom, reglages in {
            "production": {"SENIORS_ENV": "production"},
            "recette": {"SENIORS_ENV": "recette"},
            "base habituelle en test": {"SENIORS_ENV": "test", **base(NAME="seniors")},
            "base habituelle en dev": {"SENIORS_ENV": "dev", **base(NAME="seniors")},
            "socket du serveur": {"SENIORS_ENV": "dev", **base(NAME="seniors_e2e", HOST="")},
            "base distante": {"SENIORS_ENV": "dev", **base(NAME="seniors_e2e", HOST="base.exemple.fr")},
        }.items():
            with self.subTest(nom), override_settings(**reglages), self.assertRaises(CommandError):
                self.lancer()
        self.assertFalse(Agent.objects.filter(email="e2e-admin@exemple.invalid").exists())
