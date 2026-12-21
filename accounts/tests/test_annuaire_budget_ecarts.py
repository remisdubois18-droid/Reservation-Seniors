"""Chantier 13 ter : trois écarts restants de la connexion par l'annuaire (suite de COD-02 et AUT-02).

a) Mot de passe vide, fait seulement d'espaces ou contenant le caractère nul : refusé au tout début de
   verifier_mot_de_passe, avant toute lecture de compte et tout bail, avec le message de refus unique.
b) Politique de l'annuaire abaissée alors que le compteur de la période atteint déjà le nouveau N : la suspension est
   posée sans rien envoyer.
c) « Débloquer » pendant un échange arrêté avant l'envoi : un seul essai rendu, jamais deux.
"""

import datetime as dt
from unittest import mock

from django.db import connection
from django.test import Client, RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from accounts import directory, services
from accounts.tests.test_annuaire_budget import REFUS, regler_politique
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, serveur_ldap_factice
from core import timeutils
from core.models import Agent, Evenement, ModeConnexion
from core.tests.fabriques import connecter, creer_agent


@override_settings(**LDAP)
class EcartsDuBudgetDeLAnnuaire(TestCase):
    def setUp(self):
        from ldap3 import MOCK_SYNC

        for cible, valeur in (("_serveur", serveur_ldap_factice()), ("_strategie", MOCK_SYNC)):
            patch = mock.patch.object(directory, cible, return_value=valeur)
            patch.start()
            self.addCleanup(patch.stop)
        self.agent = Agent.objects.create(email="jean@ex.fr", nom_complet="Jean Dupré",
                                          mode_connexion=ModeConnexion.LDAP, identifiant_externe=GUID)

    def essai(self, mot_de_passe="faux"):
        return Client().post("/connexion/", {"email": "jean@ex.fr", "mot_de_passe": mot_de_passe})

    def relu(self):
        self.agent.refresh_from_db()
        return self.agent

    # a) Mot de passe impossible : refusé avant toute lecture de compte et tout bail.

    def test_mot_de_passe_impossible_refuse_avant_toute_lecture_de_compte(self):
        table = Agent._meta.db_table
        for mot_de_passe in ("", "   ", "\t \n", "Annu\x00aire-1", "\x00"):
            with self.subTest(repr(mot_de_passe)):
                requete = RequestFactory().post("/connexion/")
                requete.client_ip = "203.0.113.9"
                with mock.patch.object(services, "_prendre_bail_annuaire") as bail, \
                        mock.patch.object(directory, "authentifier") as annuaire, \
                        CaptureQueriesContext(connection) as requetes:
                    issue, agent = services.verifier_mot_de_passe(requete, "jean@ex.fr", mot_de_passe)
                self.assertEqual((issue, agent), (services.REFUSE, None))
                bail.assert_not_called()
                annuaire.assert_not_called()
                lues = [q["sql"] for q in requetes.captured_queries if table in q["sql"]]
                self.assertEqual(lues, [])  # aucun compte lu
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (0, None))

    def test_mot_de_passe_impossible_meme_message_et_aucun_bail(self):
        vu = []

        def prendre(agent):
            vu.append(agent)
            return None

        with mock.patch.object(services, "_prendre_bail_annuaire", side_effect=prendre):
            self.assertContains(self.essai("   "), REFUS)
        self.assertEqual(vu, [])

    # b) Politique abaissée : compteur déjà au nouveau N, suspension posée sans rien envoyer.

    def test_seuil_abaisse_compteur_deja_au_seuil_suspension_sans_envoi(self):
        for partis, seuil in ((2, 4), (2, 3), (1, 3)):  # 2 partis puis N = 2 ; 2 puis N = 1 ; 1 puis N = 1
            with self.subTest(partis=partis, seuil=seuil):
                Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=partis, annuaire_bloque_jusqua=None)
                regler_politique(seuil, 10)
                with mock.patch.object(directory, "authentifier") as annuaire:
                    self.assertContains(self.essai(), REFUS)
                annuaire.assert_not_called()
                agent = self.relu()
                self.assertEqual(agent.echecs_annuaire, 0)  # nouvelle période après la suspension
                self.assertGreater(agent.annuaire_bloque_jusqua, timeutils.now() + dt.timedelta(minutes=29))

    def test_debloquer_apres_un_seuil_abaisse_rend_un_essai(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=2)  # 2 partis sous N = 3
        regler_politique(4, 10)  # N = 2 : la période a déjà son compte, sans suspension encore posée
        services.debloquer(self.agent)
        self.assertEqual(self.relu().echecs_annuaire, 1)  # N − 1 : un essai
        with mock.patch.object(directory, "authentifier",
                               return_value=directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)) as envoi:
            for _ in range(3):
                self.essai()
        self.assertEqual(envoi.call_count, 1)

    # c) « Débloquer » pendant un échange arrêté avant l'envoi : un seul essai rendu.

    def test_compteur_change_pendant_l_echange_essai_non_rendu(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=0)

        def annuaire(*_args):
            Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=2)  # bail inchangé, compteur changé
            return directory.Resultat(directory.INDISPONIBLE)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()
        self.assertEqual(self.relu().echecs_annuaire, 2)

    def _debloquer_pendant_un_echange_arrete_avant_l_envoi(self):
        def annuaire(*_args):
            services.debloquer(Agent.objects.get(pk=self.agent.pk))
            return directory.Resultat(directory.INDISPONIBLE)  # rien n'est parti

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()

    def test_debloquer_pendant_un_echange_arrete_avant_l_envoi_un_seul_essai_rendu(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=2)  # N = 3 : ce mot de passe est le N-ième
        self._debloquer_pendant_un_echange_arrete_avant_l_envoi()
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (2, None))  # N − 1 : un essai
        envoyes = []

        def annuaire(*_args):
            envoyes.append(1)
            return directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            for _ in range(3):
                self.essai()
        self.assertEqual(len(envoyes), 1)

    def test_debloquer_apres_un_seuil_releve_pendant_l_echange_un_seul_essai_rendu(self):
        regler_politique(4, 10)  # N = 2
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=1)  # ce mot de passe est le N-ième

        def annuaire(*_args):
            regler_politique(5, 10)  # N = 3 : « Débloquer » remet le compteur à 2, comme au moment du bail
            services.debloquer(Agent.objects.get(pk=self.agent.pk))
            return directory.Resultat(directory.INDISPONIBLE)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (2, None))  # N − 1 : un essai

    def test_echange_arrete_avant_l_envoi_sans_deblocage_essai_rendu(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=2)  # le N-ième, rien ne part
        with mock.patch.object(directory, "authentifier", return_value=directory.Resultat(directory.INDISPONIBLE)):
            self.essai()
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (2, None))

    def test_journal_et_confirmation_du_deblocage(self):
        Agent.objects.filter(pk=self.agent.pk).update(
            echecs_annuaire=0, annuaire_bloque_jusqua=timeutils.now() + dt.timedelta(minutes=30))
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        confirmation = admin.get(f"/administration/collegues/{self.agent.uuid}/debloquer/")
        self.assertNotContains(confirmation, "remis à zéro")
        self.assertContains(confirmation, "un seul essai lui est rendu")
        admin.post(f"/administration/collegues/{self.agent.uuid}/debloquer/")
        evenement = Evenement.objects.filter(action="compte_debloque", cible_agent=self.agent).get()
        self.assertEqual(evenement.resume, "Compte débloqué (suspension levée ; annuaire : un seul essai rendu)")

    def test_journal_du_deblocage_compte_local(self):
        local = creer_agent()
        Agent.objects.filter(pk=local.pk).update(echecs_connexion=5,
                                                 verrouille_jusqua=timeutils.now() + dt.timedelta(minutes=1))
        services.debloquer(local)
        evenement = Evenement.objects.filter(action="compte_debloque", cible_agent=local).get()
        self.assertEqual(evenement.resume, "Compte débloqué (suspension levée, essais faux remis à zéro)")
