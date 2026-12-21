"""Annuaire (LDAP) : contrôles repris de Rendevo (audit du 21 décembre 2026, constat COD-02).

- le journal interne de ldap3 écrit les échanges, mots de passe compris : s'il est allumé, rien n'est envoyé ;
- aucune référence vers un autre serveur ni aucun alias suivis ; nom du serveur annoncé dans la poignée de main
  TLS (SNI) ;
- nom affiché à l'administrateur sans caractère de contrôle ni de mise en forme invisible ;
- réglages : caractères de contrôle et parenthèses du filtre vérifiés.
"""

from unittest import mock

import ldap3
import ldap3.utils.log
from django.test import TestCase, override_settings

from accounts import directory
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, serveur_ldap_factice


@override_settings(**LDAP)
class Echanges(TestCase):
    def setUp(self):
        self.serveur = serveur_ldap_factice()
        for nom, valeur in (("_serveur", self.serveur), ("_strategie", ldap3.MOCK_SYNC)):
            patch = mock.patch.object(directory, nom, return_value=valeur)
            patch.start()
            self.addCleanup(patch.stop)

    def test_journal_de_ldap3_allume_rien_n_est_envoye(self):
        ldap3.utils.log.set_library_log_detail_level(ldap3.utils.log.EXTENDED)
        self.addCleanup(ldap3.utils.log.set_library_log_detail_level, ldap3.utils.log.OFF)
        with mock.patch.object(ldap3.Connection, "bind", autospec=True) as liaison:
            resultat = directory.authentifier("jean@ex.fr", "Annuaire-1", GUID)
        self.assertEqual(resultat.statut, directory.INDISPONIBLE)
        liaison.assert_not_called()

    def test_alias_jamais_suivis(self):
        recherche = ldap3.Connection.search
        with mock.patch.object(ldap3.Connection, "search", autospec=True, side_effect=recherche) as espion:
            self.assertEqual(directory.rechercher("jean@ex.fr").statut, directory.TROUVE)
        self.assertEqual(espion.call_args.kwargs.get("dereference_aliases"), ldap3.DEREF_NEVER)

    def test_nom_affiche_nettoye(self):
        # Les entrées du serveur factice sont partagées par toutes ses connexions.
        connexion = ldap3.Connection(self.serveur, client_strategy=ldap3.MOCK_SYNC)
        connexion.strategy.add_entry(
            "cn=Paul,ou=agents,dc=ex,dc=fr",
            {"objectClass": ["person", "user"], "mail": "paul@ex.fr",
             "displayName": "\u202ePaul\x07  Morin\u200b", "objectGUID": "{" + GUID.replace("6e", "7e") + "}"},
        )
        self.assertEqual(directory.rechercher("paul@ex.fr").nom, "Paul Morin")


@override_settings(**LDAP)
class Serveur(TestCase):
    def test_sni_et_aucune_reference_suivie(self):
        serveur = directory._serveur("ldaps://annuaire.exemple.fr")
        self.assertEqual(serveur.tls.sni, "annuaire.exemple.fr")
        self.assertEqual(serveur.allowed_referral_hosts, [])

    @override_settings(SENIORS_LDAP_URI="ldap://annuaire.exemple.fr", SENIORS_LDAP_TLS="non")
    def test_en_clair_aucune_reference_suivie(self):
        self.assertEqual(directory._serveur("ldap://annuaire.exemple.fr").allowed_referral_hosts, [])


class Reglages(TestCase):
    def test_reglages_refuses(self):
        cas = {
            "caractère de contrôle dans le DN de base": {"SENIORS_LDAP_BASE_DN": "dc=ex,\ndc=fr"},
            "caractère de contrôle dans le compte de service": {"SENIORS_LDAP_BIND_DN": "cn=svc\x00,dc=ex,dc=fr"},
            "filtre sans parenthèses": {"SENIORS_LDAP_USER_FILTER": "objectClass=person"},
            "filtre déséquilibré": {"SENIORS_LDAP_USER_FILTER": "(&(objectClass=person)"},
            "texte entre deux filtres": {"SENIORS_LDAP_USER_FILTER": "(objectClass=person)|(mail=*)"},
            "filtre avec caractère de contrôle": {"SENIORS_LDAP_USER_FILTER": "(objectClass=person\n)"},
        }
        for nom, reglages in cas.items():
            with self.subTest(nom), override_settings(**{**LDAP, **reglages}):
                self.assertFalse(directory.est_active(), nom)

    def test_filtres_acceptes(self):
        for filtre in (
            "(&(objectClass=person)(memberOf=cn=Seniors \\28service\\29,ou=groupes,dc=ex,dc=fr))",
            "(&(objectClass=user)(memberOf:1.2.840.113556.1.4.1941:=cn=Seniors,dc=ex,dc=fr))",
            "(objectClass=user)(memberOf=cn=Seniors,dc=ex,dc=fr)",  # réunis par « & » à la recherche
            "(objectClass=user) \n",  # espaces autour, comme lus dans le fichier d'environnement
        ):
            with self.subTest(filtre), override_settings(**{**LDAP, "SENIORS_LDAP_USER_FILTER": filtre}):
                self.assertTrue(directory.est_active())
