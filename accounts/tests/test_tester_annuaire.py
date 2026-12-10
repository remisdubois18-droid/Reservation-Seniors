"""Contrôle pas à pas de l'annuaire (directory.diagnostic, commande tester_annuaire), sur un annuaire simulé."""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from accounts import directory

GROUPE = "CN=GG_Seniors,OU=Groupes,DC=ex,DC=fr"
LDAP = {
    "SENIORS_LDAP_URI": "ldaps://dc01.ex.fr:636",
    "SENIORS_LDAP_CA_FILE": "",
    "SENIORS_LDAP_BASE_DN": "OU=Agents,DC=ex,DC=fr",
    "SENIORS_LDAP_BIND_DN": "CN=svc,OU=Services,DC=ex,DC=fr",
    "SENIORS_LDAP_BIND_PASSWORD": "pw-service",
    "SENIORS_LDAP_USER_FILTER": f"(&(objectClass=user)(memberOf={GROUPE}))",
    "SENIORS_LDAP_LOGIN_ATTRIBUTE": "mail",
}


def annuaire_simule():
    from ldap3 import MOCK_SYNC, Connection, Server

    serveur = Server("simule")
    c = Connection(serveur, user=LDAP["SENIORS_LDAP_BIND_DN"], password="pw-service", client_strategy=MOCK_SYNC)
    c.strategy.add_entry(LDAP["SENIORS_LDAP_BIND_DN"], {"userPassword": "pw-service", "objectClass": "person"})
    c.strategy.add_entry("OU=Agents,DC=ex,DC=fr", {"objectClass": "organizationalUnit", "ou": "Agents"})
    c.strategy.add_entry(GROUPE, {"objectClass": "group", "cn": "GG_Seniors"})
    c.strategy.add_entry(
        "CN=Marie,OU=Agents,DC=ex,DC=fr",
        {"objectClass": ["person", "user"], "mail": "marie@ex.fr", "memberOf": GROUPE, "displayName": "Marie Martin",
         "objectGUID": "{11111111-2222-3333-4444-555555555555}", "userPassword": "Mdp-1"},
    )
    c.strategy.add_entry(
        "CN=Paul,OU=Agents,DC=ex,DC=fr",
        {"objectClass": ["person", "user"], "mail": "paul@ex.fr", "memberOf": "CN=GG_Voirie,OU=Groupes,DC=ex,DC=fr",
         "objectGUID": "{66666666-7777-8888-9999-000000000000}", "userPassword": "Mdp-2"},
    )
    return serveur


@override_settings(**LDAP)
class Diagnostic(SimpleTestCase):
    def setUp(self):
        from ldap3 import MOCK_SYNC

        for cible, valeur in (("_serveur", annuaire_simule()), ("_strategie", MOCK_SYNC)):
            patch = mock.patch.object(directory, cible, return_value=valeur)
            patch.start()
            self.addCleanup(patch.stop)

    def libelles(self, adresse=""):
        return [(e.reussi, e.libelle) for e in directory.diagnostic(adresse)]

    def test_tout_va_bien(self):
        etapes = self.libelles("marie@ex.fr")
        self.assertTrue(all(reussi for reussi, _ in etapes), etapes)
        self.assertIn((True, f"Groupe trouvé : {GROUPE}"), etapes)
        self.assertIn((True, "1 compte(s) de l'annuaire peuvent être rattachés par l'administrateur"), etapes)
        self.assertEqual(etapes[-1], (True, "marie@ex.fr trouvée dans l'annuaire : Marie Martin"))

    def test_agent_hors_du_groupe(self):
        self.assertEqual(self.libelles("paul@ex.fr")[-1], (False, "paul@ex.fr introuvable avec ces réglages"))

    def test_mauvais_mot_de_passe_du_compte_de_service(self):
        with override_settings(SENIORS_LDAP_BIND_PASSWORD="faux"):
            self.assertEqual(self.libelles()[-1], (False, "Compte de service refusé par l'annuaire"))

    def test_endroit_et_groupe_introuvables(self):
        with override_settings(SENIORS_LDAP_BASE_DN="OU=Inconnue,DC=ex,DC=fr"):
            self.assertEqual(self.libelles()[-1], (False, "Endroit où chercher introuvable : OU=Inconnue,DC=ex,DC=fr"))
        with override_settings(SENIORS_LDAP_USER_FILTER="(&(objectClass=user)(memberOf=CN=Absent,DC=ex,DC=fr))"):
            self.assertEqual(self.libelles()[-1], (False, "Groupe introuvable : CN=Absent,DC=ex,DC=fr"))

    def test_aucun_compte(self):
        with override_settings(SENIORS_LDAP_USER_FILTER=f"(&(objectClass=user)(memberOf={GROUPE})(mail=personne))"):
            self.assertEqual(self.libelles()[-1], (False, "Aucun compte ne peut être rattaché avec ces réglages"))

    def test_reglages_incomplets(self):
        with override_settings(SENIORS_LDAP_URI="ldap://dc01.ex.fr"):
            etape = directory.diagnostic()[0]
        self.assertFalse(etape.reussi)
        self.assertIn("ldaps://", etape.conseil)

    def test_connexion_impossible_expliquee(self):
        cas = [
            ("socket ssl wrapping error: certificate {...} doesn't match any name in ['10.0.0.5']",
             "Le nom du serveur ne correspond pas au certificat de l'annuaire"),
            ("socket ssl wrapping error: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
             "Certificat de l'annuaire non reconnu"),
            ("socket connection error while opening: timed out", "L'annuaire ne répond pas (délai dépassé)"),
            ("socket connection error while opening: [Errno -2] Name or service not known",
             "Nom du serveur de l'annuaire inconnu"),
            ("invalid server address", "Nom du serveur de l'annuaire inconnu"),
            ("socket connection error while opening: [Errno 111] Connection refused",
             "Connexion refusée par le serveur de l'annuaire"),
        ]
        for message, libelle in cas:
            with self.subTest(libelle), mock.patch.object(directory, "_serveur", side_effect=OSError(message)):
                etapes = directory.diagnostic()
                self.assertEqual((etapes[-1].reussi, etapes[-1].libelle), (False, libelle))

    def test_commande(self):
        sortie = StringIO()
        call_command("tester_annuaire", "marie@ex.fr", stdout=sortie)
        self.assertIn("[OK]     marie@ex.fr trouvée dans l'annuaire : Marie Martin", sortie.getvalue())
        self.assertNotIn("pw-service", sortie.getvalue())
        sortie = StringIO()
        with self.assertRaises(SystemExit) as fin:
            call_command("tester_annuaire", "paul@ex.fr", stdout=sortie)
        self.assertEqual(fin.exception.code, 1)
        self.assertIn("[ÉCHEC]  paul@ex.fr introuvable avec ces réglages", sortie.getvalue())
        self.assertIn("         → L'adresse doit figurer dans « mail » du compte", sortie.getvalue())

    def test_serveur_de_secours(self):
        """Le premier serveur ne répond pas : le second sert, et le contrôle signale celui qui manque."""
        simule = annuaire_simule()

        def serveur(uri):
            if "dc01" in uri:
                raise OSError("socket connection error while opening: timed out")
            return simule

        with override_settings(SENIORS_LDAP_URI="ldaps://dc01.ex.fr:636 ldaps://dc02.ex.fr:636"), \
                mock.patch.object(directory, "_serveur", side_effect=serveur):
            etapes = self.libelles("marie@ex.fr")
            self.assertEqual(directory.rechercher("marie@ex.fr").statut, directory.TROUVE)
            self.assertEqual(directory.authentifier("marie@ex.fr", "Mdp-1", "11111111-2222-3333-4444-555555555555")
                             .statut, directory.OK)
            self.assertEqual(directory.authentifier("marie@ex.fr", "faux", "11111111-2222-3333-4444-555555555555")
                             .statut, directory.MAUVAIS_MOT_DE_PASSE)
        self.assertEqual(etapes[0], (True, "Réglages complets (ldaps://dc01.ex.fr:636, ldaps://dc02.ex.fr:636)"))
        self.assertIn((False, "dc01.ex.fr : L'annuaire ne répond pas (délai dépassé)"), etapes)
        self.assertIn((True, "dc02.ex.fr : connexion chiffrée établie, certificat de l'annuaire reconnu"), etapes)
        self.assertEqual(etapes[-1], (True, "marie@ex.fr trouvée dans l'annuaire : Marie Martin"))

    def test_aucun_serveur_ne_repond(self):
        with override_settings(SENIORS_LDAP_URI="ldaps://dc01.ex.fr ldaps://dc02.ex.fr"), \
                mock.patch.object(directory, "_serveur", side_effect=OSError("timed out")):
            self.assertEqual(directory.rechercher("marie@ex.fr").statut, directory.INDISPONIBLE)
            etapes = self.libelles()
        self.assertEqual([e for e in etapes if not e[0]], [
            (False, "dc01.ex.fr : L'annuaire ne répond pas (délai dépassé)"),
            (False, "dc02.ex.fr : L'annuaire ne répond pas (délai dépassé)"),
        ])

    def test_un_secours_non_chiffre_est_refuse(self):
        with override_settings(SENIORS_LDAP_URI="ldaps://dc01.ex.fr ldap://dc02.ex.fr"):
            self.assertFalse(directory.est_active())
            self.assertIn("ldaps://", directory.diagnostic()[0].conseil)

    def test_commande_sans_annuaire(self):
        sortie = StringIO()
        with override_settings(SENIORS_LDAP_URI=""):
            call_command("tester_annuaire", stdout=sortie)
        self.assertIn("non réglée", sortie.getvalue())


class GroupeDuFiltre(SimpleTestCase):
    def test_formes_reconnues(self):
        cas = [
            ("", ""),
            ("(&(objectClass=user)(objectCategory=person))", ""),
            (f"(&(objectClass=user)(memberOf={GROUPE}))", GROUPE),
            (f"(&(objectClass=user)(memberOf:1.2.840.113556.1.4.1941:={GROUPE})(!(x=2)))", GROUPE),
            (r"(memberOf:1.2.840.113556.1.4.1941:=CN=Seniors \28agents\29\5c,OU=G,DC=ex,DC=fr)",
             r"CN=Seniors (agents)\,OU=G,DC=ex,DC=fr"),
            (r"(memberOf=CN=Aîn\c3\a9s,DC=ex,DC=fr)", "CN=Aînés,DC=ex,DC=fr"),
        ]
        for filtre, attendu in cas:
            with self.subTest(filtre):
                self.assertEqual(directory.groupe_du_filtre(filtre), attendu)
