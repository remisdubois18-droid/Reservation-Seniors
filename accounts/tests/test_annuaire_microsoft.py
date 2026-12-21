"""Connexion facultative par l'annuaire (LDAP) et par le compte Microsoft (OIDC), désactivées par défaut."""

import base64
import hashlib
import json
import time
from pathlib import Path
from unittest import mock

from django.test import Client, TestCase, override_settings

from accounts import directory, oidc, totp
from core import timeutils
from core.models import Agent, Evenement, ModeConnexion

LDAP = {
    "SENIORS_LDAP_URI": "ldaps://annuaire.exemple.fr",
    "SENIORS_LDAP_BASE_DN": "dc=ex,dc=fr",
    "SENIORS_LDAP_BIND_DN": "cn=svc,dc=ex,dc=fr",
    "SENIORS_LDAP_BIND_PASSWORD": "pw-service",
}
GUID = "6e8a8c5d-3f43-4f86-9f2b-1f5b6f6f2a11"


def serveur_ldap_factice():
    from ldap3 import MOCK_SYNC, Connection, Server

    serveur = Server("factice")
    c = Connection(serveur, user="cn=svc,dc=ex,dc=fr", password="pw-service", client_strategy=MOCK_SYNC)
    c.strategy.add_entry("cn=svc,dc=ex,dc=fr", {"userPassword": "pw-service", "objectClass": "person"})
    c.strategy.add_entry(
        "cn=Jean,ou=agents,dc=ex,dc=fr",
        {"userPassword": "Annuaire-1", "objectClass": ["person", "user"], "mail": "jean@ex.fr",
         "displayName": "Jean Dupré", "objectGUID": "{" + GUID + "}"},
    )
    return serveur


@override_settings(**LDAP)
class Annuaire(TestCase):
    def setUp(self):
        from ldap3 import MOCK_SYNC

        serveur = serveur_ldap_factice()
        patch_serveur = mock.patch.object(directory, "_serveur", return_value=serveur)
        patch_strategie = mock.patch.object(directory, "_strategie", return_value=MOCK_SYNC)
        patch_serveur.start()
        patch_strategie.start()
        self.addCleanup(patch_serveur.stop)
        self.addCleanup(patch_strategie.stop)

    def test_desactive_par_defaut(self):
        with override_settings(SENIORS_LDAP_URI=""):
            self.assertFalse(directory.est_active())

    def test_ldap_non_chiffre_refuse(self):
        with override_settings(SENIORS_LDAP_URI="ldap://annuaire"):
            self.assertFalse(directory.est_active())

    def test_rechercher(self):
        resultat = directory.rechercher("jean@ex.fr")
        self.assertEqual(resultat.statut, directory.TROUVE)
        self.assertEqual(resultat.identifiant, GUID)
        self.assertEqual(resultat.nom, "Jean Dupré")  # nom lisible, accents compris
        self.assertEqual(directory.rechercher("personne@ex.fr").statut, directory.INTROUVABLE)

    def test_authentifier(self):
        self.assertEqual(directory.authentifier("jean@ex.fr", "Annuaire-1", GUID).statut, directory.OK)
        self.assertEqual(directory.authentifier("jean@ex.fr", "faux", GUID).statut, directory.MAUVAIS_MOT_DE_PASSE)
        self.assertEqual(directory.authentifier("jean@ex.fr", "", GUID).statut, directory.MAUVAIS_MOT_DE_PASSE)
        autre = "00000000-0000-0000-0000-000000000000"
        self.assertEqual(directory.authentifier("jean@ex.fr", "Annuaire-1", autre).statut, directory.IDENTITE_DIFFERENTE)

    def test_injection_de_filtre_echappee(self):
        self.assertEqual(directory.rechercher("*)(mail=*").statut, directory.INTROUVABLE)

    def test_connexion_d_un_agent_rattache(self):
        Agent.objects.create(
            email="jean@ex.fr", nom_complet="Jean Dupré", mode_connexion=ModeConnexion.LDAP, identifiant_externe=GUID
        )
        client = Client()
        reponse = client.post("/connexion/", {"email": "jean@ex.fr", "mot_de_passe": "Annuaire-1"})
        self.assertRedirects(reponse, "/connexion/activation/", fetch_redirect_response=False)

    def test_budget_annuaire_3_echecs(self):
        agent = Agent.objects.create(
            email="jean@ex.fr", nom_complet="Jean Dupré", mode_connexion=ModeConnexion.LDAP, identifiant_externe=GUID
        )
        client = Client()
        for _ in range(3):
            client.post("/connexion/", {"email": "jean@ex.fr", "mot_de_passe": "faux"})
        agent.refresh_from_db()
        # Compteur propre à l'annuaire (comme Rendevo) : le compteur des codes et mots de passe locaux ne bouge pas.
        # Au 3e, suspension posée ; le compteur repart de zéro pour la période suivante.
        self.assertEqual((agent.echecs_annuaire, agent.echecs_connexion), (0, 0))
        self.assertIsNotNone(agent.annuaire_bloque_jusqua)
        self.assertGreater(agent.annuaire_bloque_jusqua,
                           timeutils.now() + __import__("datetime").timedelta(minutes=25))

    def test_annuaire_injoignable(self):
        Agent.objects.create(
            email="jean@ex.fr", nom_complet="Jean Dupré", mode_connexion=ModeConnexion.LDAP, identifiant_externe=GUID
        )
        with mock.patch.object(directory, "_serveur", side_effect=OSError("réseau")):
            reponse = Client().post("/connexion/", {"email": "jean@ex.fr", "mot_de_passe": "Annuaire-1"})
        # Même message que tout autre refus (AUT-05) ; l'administrateur voit la panne au journal.
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")
        self.assertContains(reponse, "l’annuaire ne répond peut-être pas")
        self.assertTrue(Evenement.objects.filter(action="annuaire_indisponible").exists())


# --- OpenID Connect ---------------------------------------------------------------------------------

DONNEES = json.loads((Path(__file__).parent / "oidc_cle_test.json").read_text())
N, E, D = int(DONNEES["n"], 16), int(DONNEES["e"], 16), int(DONNEES["d"], 16)
ISSUER = "https://login.microsoftonline.com/11111111-2222-3333-4444-555555555555/v2.0"
TENANT = "11111111-2222-3333-4444-555555555555"
OIDC = {
    "SENIORS_OIDC_ISSUER": ISSUER,
    "SENIORS_OIDC_CLIENT_ID": "client-seniors",
    "SENIORS_OIDC_CLIENT_SECRET": "secret-client",
    "SENIORS_OIDC_TENANT_ID": TENANT,
}
OID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def b64(octets):
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


def signer(entete, charge):
    message = f"{b64(json.dumps(entete).encode())}.{b64(json.dumps(charge).encode())}".encode()
    k = (N.bit_length() + 7) // 8
    t = oidc._SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    signature = pow(int.from_bytes(em, "big"), D, N).to_bytes(k, "big")
    return message.decode() + "." + b64(signature)


def jeton(nonce, nonce_force=None, **remplacements):
    nonce = nonce_force or nonce
    maintenant = int(time.time())
    charge = {"iss": ISSUER, "aud": "client-seniors", "exp": maintenant + 600, "iat": maintenant, "nbf": maintenant,
              "nonce": nonce, "tid": TENANT, "oid": OID, "name": "Inès Morin", "amr": ["pwd"], "ver": "2.0", "acct": 0}
    charge.update(remplacements)
    return signer({"alg": "RS256", "kid": "k1", "typ": "JWT"}, charge)


def fournisseur(url):
    if url.endswith("/.well-known/openid-configuration"):
        return {"issuer": ISSUER, "authorization_endpoint": "https://login.microsoftonline.com/autoriser",
                "token_endpoint": "https://login.microsoftonline.com/jeton", "jwks_uri": "https://login.microsoftonline.com/cles"}
    return {"keys": [{"kty": "RSA", "kid": "k1", "n": b64(N.to_bytes(256, "big")), "e": b64(E.to_bytes(3, "big"))}]}


@override_settings(**OIDC)
class CompteMicrosoft(TestCase):
    def setUp(self):
        oidc.reset_state()
        patch = mock.patch.object(oidc, "http_get_json", side_effect=fournisseur)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(oidc.reset_state)

    def _depart(self, client):
        reponse = client.get("/connexion/microsoft/")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("code_challenge_method=S256", reponse["Location"])
        return client.session["oidc_tentative"]

    def test_desactive_par_defaut(self):
        with override_settings(SENIORS_OIDC_ISSUER=""):
            self.assertEqual(Client().get("/connexion/microsoft/").status_code, 404)

    def test_connexion_reussie_puis_code(self):
        agent = Agent.objects.create(email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC,
                                     identifiant_externe=OID)
        agent.totp_secret = totp.generate_secret()
        agent.totp_confirme_le = timeutils.now()
        agent.save()
        client = Client()
        tentative = self._depart(client)
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"])}):
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    def test_mfa_microsoft_acceptee_si_reglee(self):
        Agent.objects.create(email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC,
                             identifiant_externe=OID)
        client = Client()
        tentative = self._depart(client)
        with override_settings(SENIORS_OIDC_TRUST_MFA=True), mock.patch.object(
            oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"], amr=["pwd", "mfa"], auth_time=int(time.time()))}
        ):
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)

    def test_compte_inconnu_refuse(self):
        client = Client()
        tentative = self._depart(client)
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"])}):
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertContains(reponse, "n’a pas accès à l’application")

    def test_verifications_du_jeton(self):
        tentative = oidc.nouvelle_tentative()
        cas = {
            "state": ({}, "autre-state"),
            "nonce": ({"nonce_force": "autre"}, None),
            "aud": ({"aud": "autre-client"}, None),
            "iss": ({"iss": "https://pirate.example/v2.0"}, None),
            "exp": ({"exp": int(time.time()) - 3600}, None),
            "tid": ({"tid": "9188040d-6c67-4c5b-b112-36a304b66dad"}, None),
        }
        for nom, (remplacements, state) in cas.items():
            with self.subTest(nom), mock.patch.object(
                oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"], **remplacements)}
            ):
                resultat = oidc.echanger("code", state or tentative["state"], tentative)
                self.assertEqual(resultat.statut, oidc.JETON_INVALIDE, nom)

    def test_signature_falsifiee(self):
        tentative = oidc.nouvelle_tentative()
        valide = jeton(tentative["nonce"])
        entete, charge, signature = valide.split(".")
        autre_charge = b64(json.dumps({"oid": "pirate"}).encode())
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": f"{entete}.{autre_charge}.{signature}"}):
            self.assertEqual(oidc.echanger("code", tentative["state"], tentative).statut, oidc.JETON_INVALIDE)

    def test_algorithme_none_refuse(self):
        tentative = oidc.nouvelle_tentative()
        faux = b64(json.dumps({"alg": "none"}).encode()) + "." + b64(b"{}") + "."
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": faux}):
            self.assertEqual(oidc.echanger("code", tentative["state"], tentative).statut, oidc.JETON_INVALIDE)

    def test_fournisseur_injoignable(self):
        tentative = oidc.nouvelle_tentative()
        with mock.patch.object(oidc, "http_post_form", side_effect=OSError):
            self.assertEqual(oidc.echanger("code", tentative["state"], tentative).statut, oidc.INDISPONIBLE)

    def test_identifiant_depuis_saisie(self):
        self.assertEqual(oidc.identifiant_depuis_saisie("{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}"), OID)
        self.assertEqual(oidc.identifiant_depuis_saisie("pas un guid"), "")

    def test_configuration_incomplete(self):
        with override_settings(SENIORS_OIDC_TENANT_ID=""):
            self.assertFalse(oidc.est_active())
