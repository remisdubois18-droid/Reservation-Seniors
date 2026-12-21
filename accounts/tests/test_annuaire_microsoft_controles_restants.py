"""Connexion par l'annuaire et Microsoft : contrôles de Rendevo restants (audit du 21 décembre 2026, constat COD-02,
chantier 13 bis ; docs/securite/socle-commun-rendevo.md).

1. Limite par adresse IP sur le départ et le retour Microsoft (rejeux en série du retour).
2. Annuaire : échec compté AVANT l'envoi du mot de passe, un seul essai à la fois par compte, issue inconnue comptée
   comme un échec : jamais plus de mots de passe faux à l'annuaire que le seuil, pour ne pas verrouiller le compte
   Windows de l'agent.
3. Pas de nouvel envoi du mot de passe au serveur de secours après une coupure pendant la vérification.
4. Seuil propre à l'annuaire, réglé par l'administrateur (« Sécurité des connexions », 3 par défaut), avec son propre
   compteur, distinct des codes faux.
5. Message de refus unique, aussi quand le compte de l'annuaire est suspendu (« trop d'essais »).
6. Mot de passe fait seulement d'espaces, ou contenant le caractère nul : refusé avant tout échange avec l'annuaire
   ou la base.
"""

import datetime as dt
import threading
from unittest import mock

from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.client import RequestFactory

from accounts import directory, oidc, services, totp
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, OIDC, fournisseur, jeton, serveur_ldap_factice
from core import timeutils
from core.models import Agent, ModeConnexion, Parametres, TentativeConnexion
from core.security import ESSAIS_MICROSOFT_PAR_IP
from core.tests.fabriques import connecter, creer_agent

REFUS = "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe."
FAUX = directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, parti=True)


def agent_annuaire(email="jean@ex.fr"):
    return Agent.objects.create(email=email, nom_complet="Jean Dupré", mode_connexion=ModeConnexion.LDAP,
                                identifiant_externe=GUID)


def essayer(mot_de_passe="faux", email="jean@ex.fr", ip="203.0.113.9"):
    return Client(REMOTE_ADDR=ip).post("/connexion/", {"email": email, "mot_de_passe": mot_de_passe})


# --- 1. Microsoft : limite par adresse IP ------------------------------------------------------------------------


@override_settings(**OIDC)
class MicrosoftLimiteParAdresse(TestCase):
    def setUp(self):
        oidc.reset_state()
        patch = mock.patch.object(oidc, "http_get_json", side_effect=fournisseur)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(oidc.reset_state)

    def remplir(self, ip="203.0.113.9", nombre=ESSAIS_MICROSOFT_PAR_IP):
        TentativeConnexion.objects.bulk_create(
            TentativeConnexion(ip=ip, objet=TentativeConnexion.Objet.MICROSOFT) for _ in range(nombre))

    def test_chaque_depart_et_retour_compte(self):
        client = Client(REMOTE_ADDR="203.0.113.9")
        self.assertEqual(client.get("/connexion/microsoft/").status_code, 302)
        client.get("/connexion/microsoft/retour/", {"code": "abc", "state": "x"})
        self.assertEqual(TentativeConnexion.objects.filter(objet=TentativeConnexion.Objet.MICROSOFT,
                                                           ip="203.0.113.9").count(), 2)

    def test_depart_refuse_au_dela_de_la_limite(self):
        self.remplir()
        with mock.patch.object(oidc, "adresse_autorisation") as autorisation:
            reponse = Client(REMOTE_ADDR="203.0.113.9").get("/connexion/microsoft/")
        self.assertEqual(reponse.status_code, 429)
        self.assertContains(reponse, "Trop d’essais depuis cet appareil", status_code=429)
        autorisation.assert_not_called()
        # Une autre adresse n'est pas gênée.
        self.assertEqual(Client(REMOTE_ADDR="198.51.100.4").get("/connexion/microsoft/").status_code, 302)

    def test_rejeux_du_retour_refuses_sans_echange_avec_microsoft(self):
        agent = Agent.objects.create(email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC,
                                     identifiant_externe="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        agent.totp_secret = totp.generate_secret()
        agent.totp_confirme_le = timeutils.now()
        agent.save()
        client = Client(REMOTE_ADDR="203.0.113.9")
        client.get("/connexion/microsoft/")
        tentative = client.session["oidc_tentative"]
        self.remplir(nombre=ESSAIS_MICROSOFT_PAR_IP - 1)
        with mock.patch.object(oidc, "http_post_form",
                               return_value={"id_token": jeton(tentative["nonce"])}) as echange:
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertEqual(reponse.status_code, 429)
        echange.assert_not_called()
        self.assertNotIn("oidc_tentative", client.session)  # la tentative ne sert plus
        with mock.patch.object(oidc, "echanger") as echanger:
            for _ in range(5):
                Client(REMOTE_ADDR="203.0.113.9").get("/connexion/microsoft/retour/", {"code": "a", "state": "b"})
        echanger.assert_not_called()

    def test_reseau_de_la_collectivite_non_limite(self):
        Parametres.objects.filter(pk=1).update(reseau_collectivite="203.0.113.0/24")
        Parametres.charger()
        self.remplir()
        self.assertEqual(Client(REMOTE_ADDR="203.0.113.9").get("/connexion/microsoft/").status_code, 302)


# --- 2 et 4. Annuaire : échecs comptés avant l'envoi, un essai à la fois, seuil propre -------------------------


@override_settings(**LDAP)
class AnnuaireEchecsComptesAvantEnvoi(TestCase):
    def setUp(self):
        self.agent = agent_annuaire()

    def test_echec_compte_et_essai_en_cours_pose_avant_l_envoi(self):
        vu = {}

        def annuaire(email, mot_de_passe, identifiant):
            frais = Agent.objects.get(pk=self.agent.pk)
            vu["echecs"], vu["essai"] = frais.echecs_annuaire, frais.annuaire_essai_jusqua
            return FAUX

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            essayer()
        self.assertEqual(vu["echecs"], 1)
        self.assertGreater(vu["essai"], timeutils.now())
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_annuaire, 1)
        self.assertIsNone(self.agent.annuaire_essai_jusqua)  # essai terminé

    def test_suspension_posee_avant_le_dernier_envoi(self):
        self.agent.echecs_annuaire = 2
        self.agent.save()
        vu = {}

        def annuaire(email, mot_de_passe, identifiant):
            vu["suspendu"] = Agent.objects.get(pk=self.agent.pk).verrouille_jusqua
            raise SystemExit  # serveur arrêté en plein échange

        with mock.patch.object(directory, "authentifier", side_effect=annuaire), self.assertRaises(SystemExit):
            services._essai_annuaire(self.agent, "faux")
        self.assertGreater(vu["suspendu"], timeutils.now() + dt.timedelta(minutes=25))
        self.agent.refresh_from_db()
        self.assertGreater(self.agent.verrouille_jusqua, timeutils.now() + dt.timedelta(minutes=25))  # gardée
        self.assertEqual(self.agent.echecs_annuaire, 3)

    def test_un_seul_essai_a_la_fois(self):
        self.agent.annuaire_essai_jusqua = timeutils.now() + dt.timedelta(seconds=20)
        self.agent.save()
        with mock.patch.object(directory, "authentifier") as annuaire:
            reponse = essayer("Annuaire-1")
        annuaire.assert_not_called()
        self.assertContains(reponse, REFUS)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_annuaire, 0)

    def test_essai_en_cours_expire_seul(self):
        self.agent.annuaire_essai_jusqua = timeutils.now() - dt.timedelta(seconds=1)
        self.agent.save()
        with mock.patch.object(directory, "authentifier", return_value=FAUX) as annuaire:
            essayer()
        annuaire.assert_called_once()

    def test_issue_inconnue_comptee_comme_un_echec(self):
        coupure = directory.Resultat(directory.INDISPONIBLE, parti=True)
        with mock.patch.object(directory, "authentifier", return_value=coupure) as annuaire:
            for _ in range(5):
                reponse = essayer("Annuaire-1")
        self.assertContains(reponse, REFUS)
        self.assertEqual(annuaire.call_count, 3)  # au plus 3 mots de passe à l'annuaire
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_annuaire, 3)
        self.assertGreater(self.agent.verrouille_jusqua, timeutils.now() + dt.timedelta(minutes=25))

    def test_exception_comptee_comme_un_echec(self):
        with mock.patch.object(directory, "authentifier", side_effect=RuntimeError("inattendu")):
            essayer()
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_annuaire, 1)

    def test_essai_arrete_avant_l_envoi_rendu(self):
        for statut in (directory.INDISPONIBLE, directory.MAL_CONFIGURE, directory.INTROUVABLE,
                       directory.IDENTITE_DIFFERENTE):
            with self.subTest(statut), mock.patch.object(directory, "authentifier",
                                                         return_value=directory.Resultat(statut)):
                essayer()
            self.agent.refresh_from_db()
            self.assertEqual(self.agent.echecs_annuaire, 0)
            self.assertIsNone(self.agent.verrouille_jusqua)

    def test_au_plus_trois_mots_de_passe_faux_a_l_annuaire(self):
        with mock.patch.object(directory, "authentifier", return_value=FAUX) as annuaire:
            for _ in range(8):
                self.assertContains(essayer(), REFUS)
        self.assertEqual(annuaire.call_count, 3)

    def test_succes_remet_le_compteur_a_zero(self):
        self.agent.echecs_annuaire = 2
        self.agent.save()
        ok = directory.Resultat(directory.OK, GUID, "Jean Dupré", parti=True)
        with mock.patch.object(directory, "authentifier", return_value=ok):
            reponse = essayer("Annuaire-1")
        self.assertEqual(reponse.status_code, 302)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_annuaire, 0)
        self.assertIsNone(self.agent.verrouille_jusqua)  # suspension posée d'avance levée

    def test_compteur_propre_distinct_des_codes_faux(self):
        # Les codes faux ne comptent pas dans les essais de l'annuaire…
        self.agent.totp_secret = totp.generate_secret()
        self.agent.totp_confirme_le = timeutils.now()
        self.agent.save()
        requete = RequestFactory().post("/connexion/code/", REMOTE_ADDR="203.0.113.9")
        requete.client_ip = "203.0.113.9"
        requete.COOKIES = {}
        for _ in range(4):
            services.verifier_code(requete, self.agent, "000000")
        self.agent.refresh_from_db()
        self.assertEqual((self.agent.echecs_connexion, self.agent.echecs_annuaire), (4, 0))
        self.assertIsNone(self.agent.verrouille_jusqua)
        # … et les mots de passe refusés par l'annuaire ne comptent pas dans ceux des codes.
        with mock.patch.object(directory, "authentifier", return_value=FAUX):
            essayer()
        self.agent.refresh_from_db()
        self.assertEqual((self.agent.echecs_connexion, self.agent.echecs_annuaire), (4, 1))
        self.assertIsNone(self.agent.verrouille_jusqua)  # ni 5 codes faux, ni 3 mots de passe

    def test_seuil_regle_par_l_administrateur(self):
        Parametres.objects.filter(pk=1).update(annuaire_essais_max=2)
        Parametres.charger()
        with mock.patch.object(directory, "authentifier", return_value=FAUX) as annuaire:
            for _ in range(4):
                essayer()
        self.assertEqual(annuaire.call_count, 2)
        self.assertEqual(Parametres().annuaire_essais_max, 3)  # valeur par défaut : celle d'avant

    def test_debloquer_ne_rend_qu_un_essai(self):
        with mock.patch.object(directory, "authentifier", return_value=FAUX):
            for _ in range(3):
                essayer()
        services.debloquer(Agent.objects.get(pk=self.agent.pk))
        with mock.patch.object(directory, "authentifier", return_value=FAUX) as annuaire:
            for _ in range(3):
                essayer()
        self.assertEqual(annuaire.call_count, 1)

    def test_compte_bascule_pendant_l_echange(self):
        def annuaire(email, mot_de_passe, identifiant):
            Agent.objects.filter(pk=self.agent.pk).update(identifiant_externe="autre", echecs_annuaire=0)
            return directory.Resultat(directory.OK, GUID, "Jean", parti=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.assertContains(essayer("Annuaire-1"), REFUS)


@override_settings(**LDAP)
class AnnuaireEssaisSimultanes(TransactionTestCase):
    """Deux essais en même temps sur le même compte : un seul mot de passe part vers l'annuaire."""

    serialized_rollback = True  # garde les données posées par les migrations pour les tests suivants

    def test_un_seul_mot_de_passe_part(self):
        agent = agent_annuaire()
        dans_l_annuaire = threading.Event()
        liberer = threading.Event()
        appels = []

        def annuaire(email, mot_de_passe, identifiant):
            appels.append(mot_de_passe)
            dans_l_annuaire.set()
            liberer.wait(5)
            return FAUX

        resultats = {}

        def premier():
            try:
                resultats["premier"] = services._essai_annuaire(agent, "faux-1")
            finally:
                connection.close()

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            fil = threading.Thread(target=premier)
            fil.start()
            self.assertTrue(dans_l_annuaire.wait(5))
            second = services._essai_annuaire(agent, "faux-2")
            liberer.set()
            fil.join(5)
        self.assertEqual(appels, ["faux-1"])
        self.assertFalse(second.parti)
        self.assertEqual(Agent.objects.get(pk=agent.pk).echecs_annuaire, 1)


# --- 3. Pas de nouvel envoi au serveur de secours après une coupure ---------------------------------------------


DEUX_SERVEURS = {**LDAP, "SENIORS_LDAP_URI": "ldaps://dc01.ex.fr ldaps://dc02.ex.fr"}


@override_settings(**DEUX_SERVEURS)
class AnnuaireUnSeulEnvoi(TestCase):
    def connexions(self, erreur_ouverture=None, erreur_liaison=None, code=49):
        creees = []

        def fabrique(serveur, utilisateur, mot_de_passe, delai=directory.DELAI):
            connexion = mock.Mock(closed=False, result={"result": code})
            connexion.bind.return_value = False
            if utilisateur != LDAP["SENIORS_LDAP_BIND_DN"]:
                if erreur_ouverture is not None:
                    connexion.open.side_effect = erreur_ouverture
                if erreur_liaison is not None:
                    connexion.bind.side_effect = erreur_liaison
                creees.append(connexion)
            return connexion

        trouve = (directory.Resultat(directory.TROUVE, GUID, "Jean"), "cn=Jean,dc=ex,dc=fr")
        patches = (mock.patch.object(directory, "_connexion", side_effect=fabrique),
                   mock.patch.object(directory, "_chercher", return_value=trouve),
                   mock.patch.object(directory, "_serveur"))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return creees

    def test_coupure_pendant_la_verification_pas_de_nouvel_envoi(self):
        from ldap3.core.exceptions import LDAPSocketReceiveError

        creees = self.connexions(erreur_liaison=LDAPSocketReceiveError("connexion coupée"))
        resultat = directory.authentifier("jean@ex.fr", "Mdp-Windows-1", GUID)
        self.assertEqual((resultat.statut, resultat.parti), (directory.INDISPONIBLE, True))
        self.assertEqual(len(creees), 1)  # le serveur de secours n'a rien reçu
        self.assertEqual(sum(c.bind.call_count for c in creees), 1)

    def test_reponse_inattendue_pas_de_nouvel_envoi(self):
        creees = self.connexions(code=51)  # « annuaire occupé » : issue inconnue
        resultat = directory.authentifier("jean@ex.fr", "Mdp-Windows-1", GUID)
        self.assertEqual((resultat.statut, resultat.parti), (directory.INDISPONIBLE, True))
        self.assertEqual(len(creees), 1)

    def test_serveur_injoignable_avant_l_envoi_secours_essaye(self):
        creees = self.connexions(erreur_ouverture=OSError("timed out"))
        resultat = directory.authentifier("jean@ex.fr", "Mdp-Windows-1", GUID)
        self.assertEqual((resultat.statut, resultat.parti), (directory.INDISPONIBLE, False))
        self.assertEqual(len(creees), 2)  # rien n'est parti : le serveur de secours est essayé
        for connexion in creees:
            connexion.bind.assert_not_called()

    def test_mauvais_mot_de_passe_parti(self):
        creees = self.connexions()
        resultat = directory.authentifier("jean@ex.fr", "faux", GUID)
        self.assertEqual((resultat.statut, resultat.parti), (directory.MAUVAIS_MOT_DE_PASSE, True))
        self.assertEqual(len(creees), 1)


# --- 5. Message de refus unique, compte de l'annuaire suspendu compris -------------------------------------------


@override_settings(**LDAP)
class AnnuaireMessageUnique(TestCase):
    def setUp(self):
        from ldap3 import MOCK_SYNC

        for nom, valeur in (("_serveur", serveur_ldap_factice()), ("_strategie", MOCK_SYNC)):
            patch = mock.patch.object(directory, nom, return_value=valeur)
            patch.start()
            self.addCleanup(patch.stop)

    def erreur(self, reponse):
        return reponse.context["erreur"]

    def test_trop_d_essais_meme_message_qu_une_adresse_inconnue(self):
        agent_annuaire()
        for _ in range(3):
            essayer("faux", ip="198.51.100.1")
        self.assertIsNotNone(Agent.objects.get(email="jean@ex.fr").verrouille_jusqua)
        with mock.patch.object(directory, "authentifier") as annuaire:
            suspendu = essayer("Annuaire-1", ip="198.51.100.2")
        annuaire.assert_not_called()  # le mot de passe n'est pas envoyé à l'annuaire
        inconnu = essayer("Annuaire-1", email="personne@ex.fr", ip="198.51.100.3")
        faux = essayer("faux", email="autre@ex.fr", ip="198.51.100.4")
        self.assertEqual(suspendu.status_code, inconnu.status_code)
        self.assertEqual(self.erreur(suspendu), self.erreur(inconnu))
        self.assertEqual(self.erreur(suspendu), self.erreur(faux))
        self.assertNotIn("Trop d’essais", suspendu.content.decode())

    def test_essai_en_cours_meme_message(self):
        agent = agent_annuaire()
        agent.annuaire_essai_jusqua = timeutils.now() + dt.timedelta(seconds=20)
        agent.save()
        self.assertEqual(self.erreur(essayer("Annuaire-1")),
                         self.erreur(essayer("x", email="personne@ex.fr", ip="198.51.100.3")))


# --- 6. Mot de passe fait seulement d'espaces ou contenant le caractère nul --------------------------------------


@override_settings(**LDAP)
class MotDePasseIntransmissible(TestCase):
    def test_refuse_avant_tout_echange_avec_l_annuaire(self):
        for mot_de_passe in ("   ", "\t \n", "Annuaire\x00-1", "\x00"):
            with self.subTest(repr(mot_de_passe)), \
                    mock.patch.object(directory, "_sur_le_premier_qui_repond") as reseau:
                resultat = directory.authentifier("jean@ex.fr", mot_de_passe, GUID)
                self.assertEqual((resultat.statut, resultat.parti), (directory.MAUVAIS_MOT_DE_PASSE, False))
                reseau.assert_not_called()

    def test_refuse_avant_tout_echange_avec_la_base(self):
        agent = agent_annuaire()
        local = creer_agent(email="claire@ex.fr")
        local.set_password("   ")
        local.save()
        requete = RequestFactory().post("/connexion/")
        requete.client_ip = "203.0.113.9"
        requete.COOKIES = {}
        for email, mot_de_passe in (("jean@ex.fr", "    "), ("claire@ex.fr", "   "), ("jean@ex.fr", "a\x00b")):
            with self.subTest(email=email, mot_de_passe=repr(mot_de_passe)), \
                    mock.patch.object(directory, "authentifier") as annuaire, \
                    mock.patch.object(Agent.objects, "filter", wraps=Agent.objects.filter) as recherche:
                issue, trouve = services.verifier_mot_de_passe(requete, email, mot_de_passe)
                self.assertEqual((issue, trouve), (services.REFUSE, None))
                annuaire.assert_not_called()
                recherche.assert_not_called()
        agent.refresh_from_db()
        self.assertEqual(agent.echecs_annuaire, 0)

    def test_page_de_connexion_meme_reponse(self):
        agent_annuaire()
        with mock.patch.object(directory, "authentifier") as annuaire:
            espaces = essayer("     ")
            nul = essayer("Annuaire\x00-1")
        annuaire.assert_not_called()
        self.assertContains(espaces, REFUS)
        self.assertEqual(nul.status_code, 200)  # refusé par le formulaire, sans échange


# --- Réglage par l'administrateur ----------------------------------------------------------------------------


class ReglageDuSeuil(TestCase):
    def setUp(self):
        self.admin = Client()
        connecter(self.admin, creer_agent("administrateur"))

    def donnees(self, valeur):
        return {"alerte_securite_email": "", "reseau_collectivite": "", "annuaire_essais_max": valeur}

    @override_settings(**LDAP)
    def test_reglable_dans_securite_des_connexions(self):
        page = self.admin.get("/administration/parametres/securite/")
        self.assertContains(page, "Mots de passe faux avant suspension (annuaire)")
        self.assertContains(page, 'value="3"')
        self.admin.post("/administration/parametres/securite/", self.donnees("2"))
        self.assertEqual(Parametres.charger().annuaire_essais_max, 2)
        for faux in ("0", "6", "x"):
            with self.subTest(faux):
                reponse = self.admin.post("/administration/parametres/securite/", self.donnees(faux))
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(Parametres.charger().annuaire_essais_max, 2)

    def test_absent_sans_annuaire(self):
        page = self.admin.get("/administration/parametres/securite/")
        self.assertNotContains(page, "avant suspension (annuaire)")
        self.admin.post("/administration/parametres/securite/",
                        {"alerte_securite_email": "dsi@exemple.fr", "reseau_collectivite": ""})
        self.assertEqual(Parametres.charger().alerte_securite_email, "dsi@exemple.fr")
        self.assertEqual(Parametres.charger().annuaire_essais_max, 3)

    @override_settings(**LDAP)
    def test_reserve_a_l_administrateur(self):
        gestionnaire = Client()
        connecter(gestionnaire, creer_agent("gestionnaire", comptes=True, parametres=True))
        reponse = gestionnaire.post("/administration/parametres/securite/", self.donnees("5"))
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(Parametres.charger().annuaire_essais_max, 3)
