"""Connexion par l'annuaire SANS chiffrement (SENIORS_LDAP_TLS=non), sur décision de la DSI, comme Rendevo 0.7.0-rc9 :
réglages acceptés et refusés, serveur ldap3 sans TLS, contrôle pas à pas qui avertit sans échouer. Depuis l'audit du
21 décembre 2026 (AUT-07), avec une date de fin obligatoire : test_annuaire_starttls.py."""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from accounts import directory
from accounts.tests.test_tester_annuaire import LDAP, annuaire_simule
from core.tests.fabriques import MAINTENANT

EN_CLAIR = {**LDAP, "SENIORS_LDAP_URI": "ldap://dc01.ex.fr:389", "SENIORS_LDAP_TLS": "non",
            "SENIORS_LDAP_EN_CLAIR_JUSQUAU": "2026-12-31"}


class HeureFigee(SimpleTestCase):
    """Le 10 novembre 2026 : la date de fin de la liaison en clair (31 décembre) est à moins de trois mois."""

    def setUp(self):
        super().setUp()
        patch = mock.patch("core.timeutils.now", return_value=MAINTENANT)
        patch.start()
        self.addCleanup(patch.stop)


@override_settings(**EN_CLAIR)
class Reglages(HeureFigee):
    def test_ldap_accepte_avec_tls_non(self):
        self.assertEqual(directory.problemes_config(), [])
        self.assertTrue(directory.est_active())
        self.assertTrue(directory.est_en_clair())

    def test_ldaps_refuse_avec_tls_non(self):
        with override_settings(SENIORS_LDAP_URI="ldaps://dc01.ex.fr:636"):
            self.assertFalse(directory.est_active())
            self.assertIn("SENIORS_LDAP_TLS=non va avec des adresses ldap://", directory.problemes_config()[0])
        with override_settings(SENIORS_LDAP_URI="ldap://dc01.ex.fr ldaps://dc02.ex.fr"):
            self.assertFalse(directory.est_active())

    def test_ldap_refuse_sans_tls_non(self):
        for valeur in ("", "oui", "OUI"):
            with self.subTest(valeur), override_settings(SENIORS_LDAP_TLS=valeur):
                self.assertFalse(directory.est_active())
                self.assertFalse(directory.est_en_clair())
                self.assertIn("ldaps://", directory.problemes_config()[0])

    def test_valeur_inconnue_refusee(self):
        for valeur in ("no", "false", "0", "sans"):
            with self.subTest(valeur), override_settings(SENIORS_LDAP_TLS=valeur):
                self.assertFalse(directory.est_active())
                self.assertIn("SENIORS_LDAP_TLS doit", directory.problemes_config()[0])

    def test_majuscules_et_espaces_toleres(self):
        with override_settings(SENIORS_LDAP_TLS=" Non "):
            self.assertTrue(directory.est_active())

    def test_fichier_d_autorite_ignore(self):
        with override_settings(SENIORS_LDAP_CA_FILE="/fichier/absent.pem"):
            self.assertTrue(directory.est_active())

    def test_serveur_sans_tls(self):
        serveur = directory._serveur("ldap://dc01.ex.fr:389")
        self.assertFalse(serveur.ssl)
        self.assertIsNone(serveur.tls)
        self.assertEqual((serveur.host, serveur.port), ("dc01.ex.fr", 389))

    def test_serveur_chiffre_inchange(self):
        with override_settings(SENIORS_LDAP_TLS="", SENIORS_LDAP_URI="ldaps://dc01.ex.fr:636"):
            serveur = directory._serveur("ldaps://dc01.ex.fr:636")
        self.assertTrue(serveur.ssl)
        self.assertIsNotNone(serveur.tls)


@override_settings(**EN_CLAIR)
class Diagnostic(HeureFigee):
    def setUp(self):
        super().setUp()
        from ldap3 import MOCK_SYNC

        for cible, valeur in (("_serveur", annuaire_simule()), ("_strategie", MOCK_SYNC)):
            patch = mock.patch.object(directory, cible, return_value=valeur)
            patch.start()
            self.addCleanup(patch.stop)

    def test_avertit_sans_echouer(self):
        etapes = directory.diagnostic("marie@ex.fr")
        self.assertTrue(all(e.reussi for e in etapes), etapes)
        avertissements = [e for e in etapes if e.avertissement]
        self.assertEqual(len(avertissements), 1)
        self.assertIn("SANS chiffrement jusqu'au 31/12/2026", avertissements[0].libelle)
        self.assertIn("EN CLAIR", avertissements[0].conseil)
        self.assertIn("Le 31/12/2026 au soir, la connexion par l'annuaire sera coupée", avertissements[0].conseil)
        self.assertIn("Connexion établie SANS chiffrement", [e.libelle for e in etapes])

    def test_commande_affiche_attention_et_reussit(self):
        sortie = StringIO()
        call_command("tester_annuaire", "marie@ex.fr", stdout=sortie)
        texte = sortie.getvalue()
        self.assertIn("[ATTENTION] Liaison SANS chiffrement", texte)
        self.assertIn("Connexion par l'annuaire prête", texte)
        self.assertNotIn("pw-service", texte)

    def test_connexion_et_mot_de_passe(self):
        self.assertEqual(directory.authentifier("marie@ex.fr", "Mdp-1", "11111111-2222-3333-4444-555555555555")
                         .statut, directory.OK)
        self.assertEqual(directory.authentifier("marie@ex.fr", "faux", "11111111-2222-3333-4444-555555555555")
                         .statut, directory.MAUVAIS_MOT_DE_PASSE)

    def test_code_8_explique(self):
        service = mock.Mock(result={"result": 8, "description": "strongerAuthRequired"})
        etape = directory._refus_du_compte_de_service(service)
        self.assertFalse(etape.reussi)
        self.assertIn("code 8", etape.libelle)
        self.assertIn("ldaps://", etape.conseil)

    def test_port_389_conseille(self):
        with mock.patch.object(directory, "_serveur", side_effect=OSError("timed out")):
            etape = directory.diagnostic()[-1]
        self.assertFalse(etape.reussi)
        self.assertIn("389", etape.conseil)
