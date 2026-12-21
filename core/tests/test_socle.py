"""Socle : configuration, chiffrement, jours fériés, journal, en-têtes de sécurité, pages d'erreur."""

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

from django.test import Client, TestCase, override_settings

from core import chiffrement, feries, journal, timeutils
from core.journal import C
from core.models import Agent, Evenement, Parametres
from core.tests.fabriques import connecter, creer_agent, creer_participant

RACINE = Path(__file__).resolve().parents[2]


class Configuration(TestCase):
    def _demarrer(self, env):
        environnement = {k: v for k, v in os.environ.items() if not k.startswith("SENIORS_")}
        environnement.update(env)
        return subprocess.run(  # noqa: S603
            [sys.executable, "-c", "import django, os; os.environ['DJANGO_SETTINGS_MODULE']='seniors.settings'; "
             "from django.conf import settings; settings.SECRET_KEY"],
            cwd=RACINE, env=environnement, capture_output=True, text=True, timeout=60,
        )

    def test_sans_indication_production_et_cle_secrete_obligatoire(self):
        resultat = self._demarrer({})
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("SENIORS_SECRET_KEY", resultat.stderr)

    def test_faute_de_frappe_sur_l_environnement_refusee(self):
        resultat = self._demarrer({"SENIORS_ENV": "prod"})
        self.assertNotEqual(resultat.returncode, 0)

    def test_production_exige_la_cle_totp(self):
        resultat = self._demarrer({"SENIORS_SECRET_KEY": "x" * 50})
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("SENIORS_TOTP_KEY", resultat.stderr)

    def test_production_exige_le_nom_et_l_adresse_du_site(self):
        resultat = self._demarrer({"SENIORS_SECRET_KEY": "x" * 50, "SENIORS_TOTP_KEY": "y" * 50})
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("SENIORS_ALLOWED_HOSTS", resultat.stderr)

    def test_production_refuse_le_mode_debogage(self):
        complet = {"SENIORS_SECRET_KEY": "x" * 50, "SENIORS_TOTP_KEY": "y" * 50,
                   "SENIORS_ALLOWED_HOSTS": "seniors.exemple.fr", "SENIORS_SITE_URL": "https://seniors.exemple.fr"}
        self.assertEqual(self._demarrer(complet).returncode, 0)
        for environnement in ("production", "recette"):
            with self.subTest(environnement=environnement):
                resultat = self._demarrer({**complet, "SENIORS_ENV": environnement, "SENIORS_DEBUG": "1"})
                self.assertNotEqual(resultat.returncode, 0)
                self.assertIn("SENIORS_DEBUG", resultat.stderr)
        self.assertEqual(self._demarrer({"SENIORS_ENV": "dev", "SENIORS_DEBUG": "1"}).returncode, 0)

    def test_dev_demarre(self):
        self.assertEqual(self._demarrer({"SENIORS_ENV": "dev"}).returncode, 0)


class Chiffrement(TestCase):
    def test_aller_retour(self):
        self.assertEqual(chiffrement.dechiffrer(chiffrement.chiffrer("ABCDEF")), "ABCDEF")

    def test_nonce_different_a_chaque_fois(self):
        self.assertNotEqual(chiffrement.chiffrer("X"), chiffrement.chiffrer("X"))

    def test_alteration_detectee(self):
        valeur = chiffrement.chiffrer("SECRET")
        altere = valeur[:-4] + ("AAAA" if not valeur.endswith("AAAA") else "BBBB")
        with self.assertRaises(chiffrement.SecretIllisible):
            chiffrement.dechiffrer(altere)

    def test_contexte_lie(self):
        with self.assertRaises(chiffrement.SecretIllisible):
            chiffrement.dechiffrer(chiffrement.chiffrer("X", b"a"), b"b")

    def test_secret_totp_chiffre_en_base(self):
        agent = creer_agent()
        agent.totp_secret = "JBSWY3DPEHPK3PXP"
        agent.save()
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("SELECT totp_secret FROM core_agent WHERE id = %s", [agent.pk])
            brut = cursor.fetchone()[0]
        self.assertTrue(brut.startswith("t1:"))
        self.assertNotIn("JBSWY3DP", brut)
        self.assertEqual(Agent.objects.get(pk=agent.pk).totp_secret, "JBSWY3DPEHPK3PXP")

    def test_cle_changee_secret_illisible_mais_conserve(self):
        agent = creer_agent()
        agent.totp_secret = "JBSWY3DPEHPK3PXP"
        agent.save()
        with override_settings(SENIORS_TOTP_KEY="une-autre-cle-de-plus-de-trente-deux-caracteres"):
            relu = Agent.objects.get(pk=agent.pk)
            self.assertEqual(relu.totp_secret, "!illisible")
            relu.save()  # la valeur brute est réenregistrée telle quelle
        self.assertEqual(Agent.objects.get(pk=agent.pk).totp_secret, "JBSWY3DPEHPK3PXP")


class JoursFeries(TestCase):
    def test_paques_et_feries_2026(self):
        self.assertEqual(feries.paques(2026), dt.date(2026, 4, 5))
        self.assertEqual(feries.ferie(dt.date(2026, 11, 11)), "Armistice 1918")
        self.assertEqual(feries.ferie(dt.date(2026, 5, 14)), "Ascension")
        self.assertEqual(feries.ferie(dt.date(2026, 5, 25)), "Lundi de Pentecôte")
        self.assertIsNone(feries.ferie(dt.date(2026, 11, 10)))


class Temps(TestCase):
    def test_formats_francais(self):
        self.assertEqual(timeutils.date_longue(dt.date(2026, 11, 10)), "mardi 10 novembre")
        self.assertEqual(timeutils.date_longue(dt.date(2026, 11, 1), True), "dimanche 1er novembre 2026")
        self.assertEqual(timeutils.heure_courte(dt.time(9, 30)), "9h30")
        self.assertEqual(timeutils.lundi_de(dt.date(2026, 11, 12)), dt.date(2026, 11, 9))

    def test_changement_d_heure(self):
        hiver = timeutils.aware(dt.datetime(2026, 11, 10, 9, 0))
        ete = timeutils.aware(dt.datetime(2026, 7, 10, 9, 0))
        self.assertEqual(hiver.utcoffset(), dt.timedelta(hours=1))
        self.assertEqual(ete.utcoffset(), dt.timedelta(hours=2))


class Journal(TestCase):
    def test_journal_sans_nom_de_participant_dans_le_resume(self):
        agent = creer_agent()
        participant = creer_participant(nom="Dupont", prenom="Bernard")
        evenement = journal.noter(agent, C.FICHE, "fiche_creee", "Fiche créée", participant=participant)
        self.assertEqual(evenement.agent_libelle, agent.nom_complet)
        self.assertNotIn("Dupont", evenement.resume)
        self.assertEqual(evenement.participant, participant)

    def test_tache_automatique(self):
        evenement = journal.noter(None, C.SYSTEME, "test", "Tâche")
        self.assertEqual(evenement.agent_libelle, "Tâche automatique")
        self.assertEqual(Evenement.objects.count(), 1)


class Pages(TestCase):
    def test_entetes_de_securite(self):
        reponse = Client().get("/connexion/")
        self.assertIn("default-src 'self'", reponse["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", reponse["Content-Security-Policy"])
        self.assertEqual(reponse["X-Frame-Options"], "DENY")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")

    def test_page_protegee_renvoie_vers_la_connexion(self):
        reponse = Client().get("/participants/")
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(reponse["Location"].startswith("/connexion/?suite=/participants/"))

    def test_session_sans_double_authentification_refusee(self):
        client = Client()
        client.force_login(creer_agent())
        self.assertEqual(client.get("/accueil/").status_code, 302)

    def test_sante(self):
        reponse = Client().get("/sante")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.content, b"ok")

    def test_404_propre(self):
        client = Client()
        connecter(client, creer_agent())
        reponse = client.get("/n-existe-pas/")
        self.assertEqual(reponse.status_code, 404)
        self.assertContains(reponse, "Page introuvable", status_code=404)

    def test_manifeste_et_service_worker(self):
        reponse = Client().get("/manifest.webmanifest")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json()["start_url"], "/accueil/")
        reponse = Client().get("/sw.js")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Service-Worker-Allowed"], "/")

    def test_mention_usage_interne(self):
        self.assertContains(Client().get("/connexion/"), "Usage interne")

    def test_bandeau_donnees_de_demonstration(self):
        client = Client()
        connecter(client, creer_agent())
        self.assertNotContains(client.get("/accueil/"), "Données de démonstration")
        Parametres.objects.filter(pk=1).update(donnees_demo=True)
        self.assertContains(client.get("/accueil/"), "Données de démonstration")
