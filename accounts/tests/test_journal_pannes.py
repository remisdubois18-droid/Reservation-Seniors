"""Pannes de l'annuaire et du compte Microsoft : leur cause est écrite dans le journal du serveur (audit du
21 décembre 2026, constat COD-07).

À chaque passage en « indisponible », le journal « seniors.auth » reçoit une ligne avec l'opération, la classe et le
message de l'exception (ou le code de l'annuaire), jamais un mot de passe, un secret, un code ni un jeton.
"""

import time
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from accounts import directory, oidc
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, OIDC, fournisseur, jeton, serveur_ldap_factice
from core import logs

SECRET_CLIENT = OIDC["SENIORS_OIDC_CLIENT_SECRET"]
MOT_DE_PASSE_SERVICE = LDAP["SENIORS_LDAP_BIND_PASSWORD"]


class Cause(SimpleTestCase):
    def test_classe_et_message(self):
        self.assertEqual(logs.cause(OSError("réseau coupé")), "OSError : réseau coupé")
        self.assertEqual(logs.cause(ValueError()), "ValueError")
        import ssl

        self.assertTrue(logs.cause(ssl.SSLCertVerificationError("certificat")).startswith("ssl.SSLCertVerificationError"))

    def test_secrets_jetons_et_parametres_masques(self):
        jeton_id = "eyJhbGciOiJSUzI1NiJ9.eyJvaWQiOiJ4In0.c2lnbmF0dXJl"
        erreur = RuntimeError(
            f"refus pour Secret-Tres-Prive avec {jeton_id} ; code=abc123&state=xyz client_secret=s3cr3t "
            f"cle {'A' * 40}\nligne suivante"
        )
        texte = logs.cause(erreur, secrets=("Secret-Tres-Prive", "", None))
        for interdit in ("Secret-Tres-Prive", jeton_id, "abc123", "xyz", "s3cr3t", "A" * 40, "\n"):
            self.assertNotIn(interdit, texte)
        self.assertIn("[jeton masqué]", texte)
        self.assertIn("code=[masqué]", texte)
        self.assertIn("ligne suivante", texte)

    def test_longueur_bornee(self):
        self.assertLessEqual(len(logs.cause(OSError("x " * 1000))), logs.TAILLE_MAX_CAUSE)


@override_settings(**OIDC)
class Microsoft(SimpleTestCase):
    def setUp(self):
        oidc.reset_state()
        self.addCleanup(oidc.reset_state)

    def lignes(self, appel):
        with self.assertLogs("seniors.auth", "WARNING") as journal:
            resultat = appel()
        texte = "\n".join(journal.output)
        self.assertNotIn(SECRET_CLIENT, texte)
        return resultat, texte

    def test_decouverte_injoignable_au_depart(self):
        with mock.patch.object(oidc, "http_get_json", side_effect=TimeoutError("délai dépassé")):
            adresse, texte = self.lignes(lambda: oidc.adresse_autorisation(oidc.nouvelle_tentative()))
        self.assertIsNone(adresse)
        self.assertIn("microsoft indisponible (départ) : TimeoutError : délai dépassé", texte)

    def test_decouverte_injoignable_au_retour(self):
        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_get_json", side_effect=ConnectionRefusedError("connexion refusée")):
            resultat, texte = self.lignes(lambda: oidc.echanger("code", tentative["state"], tentative))
        self.assertEqual(resultat.statut, oidc.INDISPONIBLE)
        self.assertIn("microsoft indisponible (découverte) : ConnectionRefusedError : connexion refusée", texte)

    def test_echange_du_code_en_panne_sans_secret_ni_code(self):
        tentative = oidc.nouvelle_tentative()
        erreur = OSError(f"échec en envoyant code=code-secret-123 client_secret={SECRET_CLIENT} {tentative['verifieur']}")
        with mock.patch.object(oidc, "http_get_json", side_effect=fournisseur), mock.patch.object(
            oidc, "http_post_form", side_effect=erreur
        ):
            resultat, texte = self.lignes(lambda: oidc.echanger("code-secret-123", tentative["state"], tentative))
        self.assertEqual((resultat.statut, resultat.detail), (oidc.INDISPONIBLE, "reseau"))
        self.assertIn("microsoft indisponible (échange du code) : OSError : échec en envoyant", texte)
        for interdit in ("code-secret-123", tentative["verifieur"]):
            self.assertNotIn(interdit, texte)

    def test_reponse_inattendue(self):
        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_get_json", side_effect=fournisseur), mock.patch.object(
            oidc, "http_post_form", return_value=["x"]
        ):
            resultat, texte = self.lignes(lambda: oidc.echanger("code", tentative["state"], tentative))
        self.assertEqual(resultat.detail, "reponse")
        self.assertIn("réponse inattendue (list)", texte)

    def test_cles_injoignables(self):
        tentative = oidc.nouvelle_tentative()

        def get(url):
            if url.endswith("/cles"):
                raise ConnectionResetError("coupure")
            return fournisseur(url)

        id_token = jeton(tentative["nonce"])
        with mock.patch.object(oidc, "http_get_json", side_effect=get), mock.patch.object(
            oidc, "http_post_form", return_value={"id_token": id_token}
        ):
            resultat, texte = self.lignes(lambda: oidc.echanger("code", tentative["state"], tentative))
        self.assertEqual(resultat.detail, "cles")
        self.assertIn("microsoft indisponible (clés de signature) : ConnectionResetError : coupure", texte)
        self.assertNotIn(id_token, texte)

    def test_connexion_reussie_rien_n_est_ecrit(self):
        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_get_json", side_effect=fournisseur), mock.patch.object(
            oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"], iat=int(time.time()))}
        ), self.assertNoLogs("seniors.auth"):
            self.assertEqual(oidc.echanger("code", tentative["state"], tentative).statut, oidc.OK)


@override_settings(**{**LDAP, "SENIORS_LDAP_URI": "ldaps://annuaire1.exemple.fr ldaps://annuaire2.exemple.fr"})
class Annuaire(TestCase):
    def lignes(self, appel):
        with self.assertLogs("seniors.auth", "WARNING") as journal:
            resultat = appel()
        texte = "\n".join(journal.output)
        self.assertNotIn(MOT_DE_PASSE_SERVICE, texte)
        self.assertNotIn("Annuaire-1", texte)
        return resultat, texte

    def test_deux_serveurs_injoignables(self):
        def serveur(uri):
            raise OSError(f"socket connection error while opening: [Errno 111] {uri} pw-service Annuaire-1")

        with mock.patch.object(directory, "_serveur", side_effect=serveur):
            resultat, texte = self.lignes(lambda: directory.authentifier("jean@ex.fr", "Annuaire-1", GUID))
        self.assertEqual(resultat.statut, directory.INDISPONIBLE)
        self.assertIn("annuaire indisponible (vérification du mot de passe, serveur annuaire1.exemple.fr) : OSError", texte)
        self.assertIn("serveur annuaire2.exemple.fr", texte)

    def test_recherche_certificat_refuse(self):
        import ssl

        with mock.patch.object(directory, "_serveur", side_effect=ssl.SSLCertVerificationError("certificat inconnu")):
            resultat, texte = self.lignes(lambda: directory.rechercher("jean@ex.fr"))
        self.assertEqual(resultat.statut, directory.INDISPONIBLE)
        self.assertIn("annuaire indisponible (recherche, serveur annuaire1.exemple.fr) : ssl.SSLCertVerificationError", texte)

    def test_liaison_refusee_pour_une_autre_raison(self):
        import ldap3

        serveur = serveur_ldap_factice()
        liaison = ldap3.Connection.bind

        def bind(connexion, *args, **kwargs):
            if connexion.user != LDAP["SENIORS_LDAP_BIND_DN"]:
                connexion.result = {"result": 51, "description": "busy"}
                return False
            return liaison(connexion, *args, **kwargs)

        with mock.patch.object(directory, "_serveur", return_value=serveur), mock.patch.object(
            directory, "_strategie", return_value=ldap3.MOCK_SYNC
        ), mock.patch.object(ldap3.Connection, "bind", autospec=True, side_effect=bind):
            resultat, texte = self.lignes(lambda: directory.authentifier("jean@ex.fr", "Annuaire-1", GUID))
        self.assertEqual(resultat.statut, directory.INDISPONIBLE)
        self.assertIn("liaison refusée, code 51 (busy)", texte)

    def test_mauvais_mot_de_passe_rien_n_est_ecrit(self):
        import ldap3

        with mock.patch.object(directory, "_serveur", return_value=serveur_ldap_factice()), mock.patch.object(
            directory, "_strategie", return_value=ldap3.MOCK_SYNC
        ), self.assertNoLogs("seniors.auth"):
            self.assertEqual(
                directory.authentifier("jean@ex.fr", "Faux-1", GUID).statut, directory.MAUVAIS_MOT_DE_PASSE
            )


class CauseLisible(SimpleTestCase):
    """Relecture : le masquage ne doit pas effacer ce qui sert au diagnostic."""

    def test_nom_du_serveur_et_guid_gardes(self):
        texte = logs.cause(OSError("certificate is not valid for 'annuaire.montlucon.fr' "
                                   "(locataire 11111111-2222-3333-4444-555555555555)"))
        self.assertIn("'annuaire.montlucon.fr'", texte)
        self.assertIn("11111111-2222-3333-4444-555555555555", texte)

    def test_secret_court_pas_cherche(self):
        # Le remplacer ferait voir qu'il vaut « refused ».
        self.assertEqual(logs.cause(OSError("Connection refused"), secrets=("refused",)), "OSError : Connection refused")


@override_settings(**OIDC)
class MicrosoftMalConfigure(SimpleTestCase):
    def setUp(self):
        oidc.reset_state()
        self.addCleanup(oidc.reset_state)

    def test_fournisseur_incoherent_note_comme_mal_configure(self):
        def get(url):
            return {"issuer": "https://pirate.example/v2.0"}

        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_get_json", side_effect=get), self.assertLogs("seniors.auth") as journal:
            self.assertIsNone(oidc.adresse_autorisation(oidc.nouvelle_tentative()))
            oidc.reset_state()
            self.assertEqual(oidc.echanger("code", tentative["state"], tentative).statut, oidc.MAL_CONFIGURE)
        texte = "\n".join(journal.output)
        self.assertIn("microsoft mal configuré (départ) : accounts.oidc.FournisseurIncoherent : emetteur", texte)
        self.assertIn("microsoft mal configuré (découverte)", texte)
        self.assertNotIn("indisponible", texte)


@override_settings(**LDAP)
class AnnuaireCompteDeService(TestCase):
    def test_compte_de_service_refuse_note(self):
        import ldap3

        serveur = serveur_ldap_factice()

        def bind(connexion, *args, **kwargs):
            connexion.result = {"result": 49, "description": "invalidCredentials"}
            return False

        with mock.patch.object(directory, "_serveur", return_value=serveur), mock.patch.object(
            directory, "_strategie", return_value=ldap3.MOCK_SYNC
        ), mock.patch.object(ldap3.Connection, "bind", autospec=True, side_effect=bind), \
                self.assertLogs("seniors.auth") as journal:
            self.assertEqual(directory.rechercher("jean@ex.fr").statut, directory.MAL_CONFIGURE)
        texte = "\n".join(journal.output)
        self.assertIn("annuaire indisponible (compte de service, serveur factice) : liaison refusée, code 49 "
                      "(invalidCredentials)", texte)
        self.assertNotIn(MOT_DE_PASSE_SERVICE, texte)
