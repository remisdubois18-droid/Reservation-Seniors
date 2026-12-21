"""Connexion Microsoft : contrôles repris de Rendevo (audit du 21 décembre 2026, constat COD-02).

Chaque test échoue avec la version 1.5.0 et passe avec la correction :
- dispense du code de l'application (SENIORS_OIDC_TRUST_MFA) seulement si Microsoft vient de redemander le mot de
  passe et la double authentification (prompt=login, max_age, auth_time de cette tentative) ;
- jeton d'identité : en-têtes, azp, ver, comptes invités (acct, idp), oid, types des dates, base64 strict ;
- fournisseur : points d'accès sur l'hôte de l'émetteur, clés de signature filtrées et rechargées au plus une fois
  par minute, émetteur propre au locataire, TLS 1.2 au moins ;
- retour : paramètre « iss » (RFC 9207), code avec caractères de contrôle.
"""

import json
import ssl
import time
import urllib.parse
from unittest import mock

from django.test import Client, TestCase, override_settings

from accounts import oidc, totp
from accounts.tests.test_annuaire_microsoft import ISSUER, OID, OIDC, TENANT, b64, fournisseur, signer
from core import timeutils
from core.models import Agent, ModeConnexion

CLIENT_ID = OIDC["SENIORS_OIDC_CLIENT_ID"]


def charge_valide(nonce_tentative, **remplacements):
    maintenant = int(time.time())
    charge = {
        "iss": ISSUER, "aud": CLIENT_ID, "exp": maintenant + 600, "iat": maintenant, "nbf": maintenant,
        "nonce": nonce_tentative, "tid": TENANT, "oid": OID, "name": "Inès Morin", "amr": ["pwd"], "ver": "2.0", "acct": 0,
    }
    charge.update(remplacements)
    return {cle: valeur for cle, valeur in charge.items() if valeur is not RETIRER}


RETIRER = object()


def jeton(nonce_tentative, entete=None, **remplacements):
    entete = entete or {"alg": "RS256", "kid": "k1", "typ": "JWT"}
    return signer(entete, charge_valide(nonce_tentative, **remplacements))


class Base(TestCase):
    def setUp(self):
        oidc.reset_state()
        self.get = mock.patch.object(oidc, "http_get_json", side_effect=fournisseur)
        self.faux_get = self.get.start()
        self.addCleanup(self.get.stop)
        self.addCleanup(oidc.reset_state)

    def echanger(self, id_token, tentative=None):
        tentative = tentative or oidc.nouvelle_tentative()
        if callable(id_token):
            id_token = id_token(tentative)
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": id_token}) as poste:
            resultat = oidc.echanger("code", tentative["state"], tentative)
        return resultat, poste


@override_settings(**OIDC)
class DispenseDuCode(Base):
    """SENIORS_OIDC_TRUST_MFA : la double authentification Microsoft doit dater de cette connexion."""

    def setUp(self):
        super().setUp()
        self.agent = Agent.objects.create(
            email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC, identifiant_externe=OID
        )
        self.agent.totp_secret = totp.generate_secret()
        self.agent.totp_confirme_le = timeutils.now()
        self.agent.save()

    def _parametres_depart(self, client):
        reponse = client.get("/connexion/microsoft/")
        self.assertEqual(reponse.status_code, 302)
        return urllib.parse.parse_qs(urllib.parse.urlsplit(reponse["Location"]).query)

    def _retour(self, **remplacements):
        client = Client()
        self._parametres_depart(client)
        tentative = client.session["oidc_tentative"]
        id_token = jeton(tentative["nonce"], **remplacements)
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": id_token}):
            return client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})

    def test_sans_dispense_microsoft_demande_le_compte(self):
        parametres = self._parametres_depart(Client())
        self.assertEqual(parametres["prompt"], ["select_account"])
        self.assertNotIn("max_age", parametres)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_avec_dispense_microsoft_redemande_le_mot_de_passe(self):
        parametres = self._parametres_depart(Client())
        self.assertEqual(parametres["prompt"], ["login"])
        self.assertEqual(parametres["max_age"], [str(oidc.AGE_MAX_JETON)])

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_mfa_sans_auth_time_le_code_est_demande(self):
        reponse = self._retour(amr=["pwd", "mfa"])
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_mfa_ancienne_le_code_est_demande(self):
        # Session Microsoft ouverte la veille : prompt=login n'a pas été suivi.
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=int(time.time()) - 86400)
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_auth_time_dans_le_futur_le_code_est_demande(self):
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=int(time.time()) + 3600)
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_auth_time_booleen_le_code_est_demande(self):
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=True)
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_auth_time_nan_le_code_est_demande(self):
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=float("nan"))
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    @override_settings(SENIORS_OIDC_TRUST_MFA=True)
    def test_mfa_de_cette_connexion_dispense_du_code(self):
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=int(time.time()))
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)

    def test_sans_reglage_mfa_recente_ne_dispense_pas(self):
        reponse = self._retour(amr=["pwd", "mfa"], auth_time=int(time.time()))
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)


@override_settings(**OIDC)
class VerificationDuJeton(Base):
    def test_jeton_complet_accepte(self):
        resultat, _ = self.echanger(lambda t: jeton(t["nonce"]))
        self.assertEqual(resultat.statut, oidc.OK)
        self.assertEqual(resultat.identifiant, OID)

    def test_refus(self):
        cas = {
            "en-tête crit": {"entete": {"alg": "RS256", "kid": "k1", "crit": ["exp"]}},
            "en-tête jku": {"entete": {"alg": "RS256", "kid": "k1", "jku": "https://pirate.example/cles"}},
            "en-tête jwk": {"entete": {"alg": "RS256", "kid": "k1", "jwk": {"kty": "RSA"}}},
            "en-tête x5u": {"entete": {"alg": "RS256", "kid": "k1", "x5u": "https://pirate.example/c.pem"}},
            "en-tête x5c": {"entete": {"alg": "RS256", "kid": "k1", "x5c": ["MIIB"]}},
            "kid absent": {"entete": {"alg": "RS256"}},
            "azp d'une autre application": {"azp": "autre-client"},
            "plusieurs audiences": {"aud": [CLIENT_ID, "autre-client"]},
            "jeton v1": {"ver": "1.0"},
            "ver absent": {"ver": RETIRER},
            "acct absent": {"acct": RETIRER},
            "compte invité (acct)": {"acct": 1},
            "compte invité (idp)": {"idp": "https://sts.windows.net/99999999-9999-9999-9999-999999999999/"},
            "compte personnel (idp)": {"idp": "live.com"},
            "oid qui n'est pas un GUID": {"oid": "pirate"},
            "émetteur avec barre finale": {"iss": ISSUER + "/"},
            "exp booléen": {"exp": True},
            "iat texte": {"iat": "maintenant"},
            "nbf texte": {"nbf": "demain"},
            "nonce non texte": {"nonce": ["x"]},
            "exp infini": {"exp": float("inf")},
            "iat NaN": {"iat": float("nan")},
        }
        for nom, remplacements in cas.items():
            with self.subTest(nom):
                oidc.reset_state()
                resultat, _ = self.echanger(lambda t, r=remplacements: jeton(t["nonce"], **r))
                self.assertEqual(resultat.statut, oidc.JETON_INVALIDE, nom)

    def test_membre_avec_idp_du_locataire_accepte(self):
        for idp in (ISSUER, f"https://sts.windows.net/{TENANT}/"):
            with self.subTest(idp):
                resultat, _ = self.echanger(lambda t, i=idp: jeton(t["nonce"], idp=i))
                self.assertEqual(resultat.statut, oidc.OK)

    def test_azp_de_cette_application_accepte(self):
        resultat, _ = self.echanger(lambda t: jeton(t["nonce"], azp=CLIENT_ID))
        self.assertEqual(resultat.statut, oidc.OK)

    def test_caractere_etranger_dans_la_signature_refuse(self):
        # base64 non strict : le caractère était ignoré et le jeton modifié accepté.
        def modifie(tentative):
            entete, charge, signature = jeton(tentative["nonce"]).split(".")
            return f"{entete}.{charge}.{signature[:10]}*{signature[10:]}"

        resultat, _ = self.echanger(modifie)
        self.assertEqual(resultat.statut, oidc.JETON_INVALIDE)

    def test_entete_qui_n_est_pas_un_objet_refuse(self):
        def liste(tentative):
            _, charge, signature = jeton(tentative["nonce"]).split(".")
            return f"{b64(json.dumps(['RS256']).encode())}.{charge}.{signature}"

        resultat, _ = self.echanger(liste)
        self.assertEqual(resultat.statut, oidc.JETON_INVALIDE)

    def test_code_avec_caractere_de_controle_refuse_sans_echange(self):
        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_post_form") as poste:
            resultat = oidc.echanger("abc\ndef", tentative["state"], tentative)
        self.assertEqual(resultat.statut, oidc.REFUSE)
        poste.assert_not_called()


def fournisseur_modifie(decouverte=None, cles=None):
    def reponse(url):
        document = fournisseur(url)
        if url.endswith("/.well-known/openid-configuration"):
            document.update(decouverte or {})
        elif cles is not None:
            document = {"keys": cles}
        return document

    return reponse


@override_settings(**OIDC)
class Fournisseur(Base):
    def test_point_de_jeton_sur_un_autre_hote_refuse(self):
        self.faux_get.side_effect = fournisseur_modifie({"token_endpoint": "https://pirate.example/jeton"})
        resultat, poste = self.echanger(lambda t: jeton(t["nonce"]))
        self.assertNotEqual(resultat.statut, oidc.OK)
        poste.assert_not_called()

    def test_page_de_connexion_sur_un_autre_hote_refusee(self):
        self.faux_get.side_effect = fournisseur_modifie(
            {"authorization_endpoint": "https://pirate.example/autoriser"}
        )
        self.assertIsNone(oidc.adresse_autorisation(oidc.nouvelle_tentative()))

    def test_fournisseur_sans_pkce_s256_refuse(self):
        self.faux_get.side_effect = fournisseur_modifie({"code_challenge_methods_supported": ["plain"]})
        self.assertIsNone(oidc.adresse_autorisation(oidc.nouvelle_tentative()))

    def test_cle_de_chiffrement_ou_autre_algorithme_ignoree(self):
        cle = fournisseur("cles")["keys"][0]
        for nom, extra in {"use enc": {"use": "enc"}, "alg RS384": {"alg": "RS384"},
                           "key_ops sans verify": {"key_ops": ["encrypt"]}}.items():
            with self.subTest(nom):
                oidc.reset_state()
                self.faux_get.side_effect = fournisseur_modifie(cles=[{**cle, **extra}])
                resultat, _ = self.echanger(lambda t: jeton(t["nonce"]))
                self.assertEqual(resultat.statut, oidc.JETON_INVALIDE)

    def test_cle_inconnue_recharge_les_cles_au_plus_une_fois_par_minute(self):
        def appels_cles():
            return sum(1 for appel in self.faux_get.call_args_list if not appel.args[0].endswith("configuration"))

        self.echanger(lambda t: jeton(t["nonce"]))
        avant = appels_cles()
        for _ in range(5):
            resultat, _ = self.echanger(lambda t: jeton(t["nonce"], entete={"alg": "RS256", "kid": "inconnue"}))
            self.assertEqual(resultat.statut, oidc.JETON_INVALIDE)
        self.assertEqual(appels_cles(), avant)

    def test_echanges_en_tls_1_2_au_moins_vers_l_hote_de_l_emetteur(self):
        self.get.stop()
        self.addCleanup(self.get.start)
        contextes = []

        def ouvreur_espion():
            contexte = oidc._contexte_tls()
            contextes.append(contexte)
            raise OSError("pas de réseau dans les tests")

        with mock.patch.object(oidc, "_ouvreur", side_effect=ouvreur_espion):
            with self.assertRaises(ValueError):
                oidc.http_get_json("https://pirate.example/.well-known/openid-configuration")
            with self.assertRaises(OSError):
                oidc.http_get_json(ISSUER + "/.well-known/openid-configuration")
        self.assertEqual(len(contextes), 1)
        self.assertGreaterEqual(contextes[0].minimum_version, ssl.TLSVersion.TLSv1_2)


class Configuration(TestCase):
    def test_reglages_refuses(self):
        cas = {
            "émetteur commun « organizations »": {
                "SENIORS_OIDC_ISSUER": "https://login.microsoftonline.com/organizations/v2.0"
            },
            "émetteur d'un autre locataire": {
                "SENIORS_OIDC_ISSUER": "https://login.microsoftonline.com/99999999-9999-9999-9999-999999999999/v2.0"
            },
            "locataire qui n'est pas un GUID": {"SENIORS_OIDC_TENANT_ID": "mairie"},
            "comptes personnels": {
                "SENIORS_OIDC_ISSUER": "https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0",
                "SENIORS_OIDC_TENANT_ID": "9188040d-6c67-4c5b-b112-36a304b66dad",
            },
            "émetteur avec paramètre": {"SENIORS_OIDC_ISSUER": ISSUER + "?x=1"},
            "secret avec espace": {"SENIORS_OIDC_CLIENT_SECRET": " secret"},
            "identifiant d'application avec espace": {"SENIORS_OIDC_CLIENT_ID": "client seniors"},
            "fichier d'autorités illisible": {"SENIORS_OIDC_CA_FILE": "/nexiste/pas.pem"},
        }
        for nom, reglages in cas.items():
            with self.subTest(nom), override_settings(**{**OIDC, **reglages}):
                self.assertFalse(oidc.est_active(), nom)
                self.assertTrue(oidc.problemes_config(), nom)

    def test_adresse_du_site_illisible_sans_erreur_500(self):
        with override_settings(**{**OIDC, "SENIORS_SITE_URL": "https://[seniors"}):
            self.assertFalse(oidc.est_active())
            self.assertEqual(Client().get("/connexion/").status_code, 200)

    def test_emetteur_avec_barre_finale_accepte(self):
        with override_settings(**{**OIDC, "SENIORS_OIDC_ISSUER": ISSUER + "/"}):
            self.assertTrue(oidc.est_active())


@override_settings(**OIDC)
class Retour(Base):
    def setUp(self):
        super().setUp()
        Agent.objects.create(
            email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC, identifiant_externe=OID
        )

    def test_parametre_iss_d_un_autre_emetteur_refuse_sans_echange(self):
        client = Client()
        client.get("/connexion/microsoft/")
        tentative = client.session["oidc_tentative"]
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"])}) as poste:
            reponse = client.get(
                "/connexion/microsoft/retour/",
                {"code": "abc", "state": tentative["state"], "iss": "https://pirate.example/v2.0"},
            )
        self.assertContains(reponse, "n’a pas abouti")
        poste.assert_not_called()

    def test_parametre_iss_de_l_emetteur_accepte(self):
        client = Client()
        client.get("/connexion/microsoft/")
        tentative = client.session["oidc_tentative"]
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"])}):
            reponse = client.get(
                "/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"], "iss": ISSUER}
            )
        self.assertRedirects(reponse, "/connexion/activation/", fetch_redirect_response=False)
