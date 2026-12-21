"""Audit du 21 décembre 2026, AUT-07 : plus de mots de passe Windows en clair vers l'annuaire sans limite de temps.

- StartTLS (SENIORS_LDAP_TLS=starttls, adresses ldap://, port 389) : la liaison passe en chiffré, certificat et nom
  du serveur vérifiés, AVANT tout envoi d'un nom ou d'un mot de passe ; refus de StartTLS = rien n'est envoyé.
- Liaison en clair (SENIORS_LDAP_TLS=non) : date de fin obligatoire, trois mois au plus ; sans elle ou passé cette
  date, la connexion par l'annuaire est fermée ; rappel aux administrateurs.
Essai réel contre un annuaire local de test (slapd) : voir le compte rendu du chantier 13 (jamais celui de la mairie).
"""

import ssl
from unittest import mock

from django.test import Client, SimpleTestCase, override_settings

from accounts import directory
from accounts.tests.test_annuaire_sans_chiffrement import EN_CLAIR, HeureFigee
from accounts.tests.test_tester_annuaire import LDAP
from core.models import Agent, Evenement, ModeConnexion
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent

STARTTLS = {**LDAP, "SENIORS_LDAP_URI": "ldap://dc01.ex.fr:389 ldap://dc02.ex.fr:389", "SENIORS_LDAP_TLS": "starttls"}
GUID = "11111111-2222-3333-4444-555555555555"


@override_settings(**STARTTLS)
class StartTLSReglages(SimpleTestCase):
    def test_aut07_starttls_accepte_avec_ldap(self):
        self.assertEqual(directory.problemes_config(), [])
        self.assertTrue(directory.est_active())
        self.assertFalse(directory.est_en_clair())
        with override_settings(SENIORS_LDAP_TLS=" StartTLS "):
            self.assertTrue(directory.est_active())

    def test_aut07_starttls_refuse_avec_ldaps(self):
        with override_settings(SENIORS_LDAP_URI="ldaps://dc01.ex.fr:636"):
            self.assertFalse(directory.est_active())
            self.assertIn("SENIORS_LDAP_TLS=starttls va avec des adresses ldap://", directory.problemes_config()[0])

    def test_aut07_fichier_d_autorite_verifie(self):
        with override_settings(SENIORS_LDAP_CA_FILE="/fichier/absent.pem"):
            self.assertIn("SENIORS_LDAP_CA_FILE introuvable", directory.problemes_config())

    def test_aut07_serveur_avec_certificat_verifie(self):
        serveur = directory._serveur("ldap://dc01.ex.fr:389")
        self.assertFalse(serveur.ssl)  # ouvert en clair, chiffré par StartTLS avant tout envoi
        self.assertEqual(serveur.tls.validate, ssl.CERT_REQUIRED)
        self.assertEqual(serveur.tls.sni, "dc01.ex.fr")
        self.assertEqual(serveur.allowed_referral_hosts, [])
        self.assertEqual((serveur.host, serveur.port), ("dc01.ex.fr", 389))


def connexion_simulee(start_tls=True):
    connexion = mock.Mock(tls_started=start_tls is True, closed=False)
    if isinstance(start_tls, Exception):
        connexion.start_tls.side_effect = start_tls
    else:
        connexion.start_tls.return_value = start_tls
    connexion.bind.return_value = True
    return connexion


@override_settings(**STARTTLS)
class StartTLSAvantToutEnvoi(SimpleTestCase):
    def test_aut07_chiffrement_avant_la_liaison(self):
        connexion = connexion_simulee()
        self.assertTrue(directory._lier(connexion))
        noms = [appel[0] for appel in connexion.mock_calls]
        self.assertEqual(noms[:3], ["open", "start_tls", "bind"])

    def test_aut07_starttls_refuse_rien_n_est_envoye(self):
        from ldap3.core.exceptions import LDAPStartTLSError

        for cas, reponse in (("refus", LDAPStartTLSError("startTLS failed - protocolError")), ("non chiffré", False),
                             ("certificat", ssl.SSLCertVerificationError("certificate verify failed"))):
            with self.subTest(cas):
                connexion = connexion_simulee(reponse)
                with self.assertRaises(Exception):  # noqa: B017 — comme un serveur injoignable
                    directory._lier(connexion)
                connexion.bind.assert_not_called()

    def test_aut07_mot_de_passe_jamais_envoye_sans_chiffrement(self):
        from ldap3.core.exceptions import LDAPStartTLSError

        connexions = []

        def fabrique(serveur, utilisateur, mot_de_passe, delai=directory.DELAI):
            connexion = connexion_simulee(LDAPStartTLSError("startTLS failed - unavailable"))
            connexions.append((connexion, mot_de_passe))
            return connexion

        with mock.patch.object(directory, "_connexion", side_effect=fabrique), \
                mock.patch.object(directory, "_ldap3"):
            resultat = directory.authentifier("marie@ex.fr", "Mdp-Windows-1", GUID)
        self.assertEqual(resultat.statut, directory.INDISPONIBLE)
        self.assertEqual(len(connexions), 2)  # le serveur de secours essayé, sans repli en clair non plus
        for connexion, _mot_de_passe in connexions:
            connexion.bind.assert_not_called()

    def test_aut07_connexion_refermee_jamais_liee_en_clair(self):
        connexion = connexion_simulee()
        connexion.closed = True
        with self.assertRaises(ConnectionError):
            directory._lier(connexion)
        connexion.bind.assert_not_called()

    def test_aut07_ldaps_sans_starttls(self):
        with override_settings(SENIORS_LDAP_TLS="", SENIORS_LDAP_URI="ldaps://dc01.ex.fr:636"):
            connexion = connexion_simulee()
            directory._lier(connexion)
        connexion.start_tls.assert_not_called()
        connexion.bind.assert_called_once()

    def test_aut07_diagnostic_explique_le_refus(self):
        from ldap3.core.exceptions import LDAPStartTLSError

        etape = directory._echec_connexion(LDAPStartTLSError("startTLS failed - unavailable"))
        self.assertIn("StartTLS", etape.libelle)
        self.assertIn("Rien n'a été envoyé en clair", etape.conseil)
        self.assertIn("389", directory._echec_connexion(OSError("timed out")).conseil)


@override_settings(**EN_CLAIR)
class EnClairAvecDateDeFin(HeureFigee):
    """Le 10 novembre 2026 (heure figée)."""

    def test_aut07_date_de_fin_obligatoire(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU=""):
            self.assertFalse(directory.est_active())
            self.assertTrue(directory.en_clair_ferme())
            self.assertIn("SENIORS_LDAP_EN_CLAIR_JUSQUAU manquant", " ".join(directory.problemes_config()))

    def test_aut07_date_illisible(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="31/12/2026"):
            self.assertFalse(directory.est_active())
            self.assertIn("AAAA-MM-JJ", " ".join(directory.problemes_config()))

    def test_aut07_date_depassee_ferme_la_connexion(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2026-11-09"):
            self.assertFalse(directory.est_active())
            self.assertTrue(directory.en_clair_ferme())
            self.assertIn("date dépassée", " ".join(directory.problemes_config()))
            with mock.patch.object(directory, "_serveur") as serveur:
                self.assertEqual(directory.authentifier("marie@ex.fr", "Mdp-1", GUID).statut, directory.MAL_CONFIGURE)
            serveur.assert_not_called()  # aucun mot de passe envoyé
            self.assertEqual(directory.diagnostic()[0].libelle, "Réglages de l'annuaire incomplets")

    def test_aut07_dernier_jour_encore_permis(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2026-11-10"):
            self.assertTrue(directory.est_active())
            self.assertFalse(directory.en_clair_ferme())

    def test_aut07_trois_mois_au_plus(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2027-02-10"):
            self.assertTrue(directory.est_active())
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2027-02-11"):
            self.assertFalse(directory.est_active())
            self.assertIn("trois mois au plus", " ".join(directory.problemes_config()))


@override_settings(**EN_CLAIR)
class RappelAuxAdministrateurs(TestAvecHeure):
    def _accueil(self, agent):
        client = Client()
        connecter(client, agent)
        return client.get("/administration/")

    def test_aut07_rappel_avec_la_date(self):
        page = self._accueil(creer_agent("administrateur"))
        self.assertContains(page, "Connexion par l’annuaire sans chiffrement")
        self.assertContains(page, "Elle sera coupée après le 31/12/2026")

    def test_aut07_rappel_connexion_coupee(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2026-11-01"):
            page = self._accueil(creer_agent("administrateur"))
        self.assertContains(page, "Connexion par l’annuaire coupée.")
        self.assertContains(page, "date réglée : 01/11/2026")

    def test_aut07_rappel_date_trop_lointaine(self):
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2027-06-30"):
            page = self._accueil(creer_agent("administrateur"))
        self.assertContains(page, "Connexion par l’annuaire coupée.")
        self.assertContains(page, "à trois mois au plus")

    def test_aut07_pas_de_rappel_sans_liaison_en_clair_ni_droit(self):
        with override_settings(**STARTTLS):
            self.assertNotContains(self._accueil(creer_agent("administrateur")), "Connexion par l’annuaire")
        agent = creer_agent("agent", comptes=False, parametres=False)
        reponse = self._accueil(agent)
        self.assertNotContains(reponse, "Connexion par l’annuaire", status_code=reponse.status_code)

    def test_aut07_agent_de_l_annuaire_refuse_une_fois_la_date_passee(self):
        Agent.objects.create(email="marie@ex.fr", nom_complet="Marie Martin", mode_connexion=ModeConnexion.LDAP,
                             identifiant_externe=GUID)
        with override_settings(SENIORS_LDAP_EN_CLAIR_JUSQUAU="2026-11-01"), \
                mock.patch.object(directory, "_serveur") as serveur:
            reponse = Client().post("/connexion/", {"email": "marie@ex.fr", "mot_de_passe": "Mdp-1"})
        serveur.assert_not_called()
        self.assertContains(reponse, "Connexion refusée")
        self.assertTrue(Evenement.objects.filter(action="annuaire_indisponible").exists())
