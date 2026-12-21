"""Contrôles de Rendevo repris avec le chantier 2 (docs/securite/socle-commun-rendevo.md) : budget des mots de passe de
l'annuaire, serveur de secours, mots de passe impossibles, limite par adresse IP du compte Microsoft.

- Mot de passe de l'annuaire : compteur propre au compte, échec compté AVANT l'envoi (bail : un seul essai à la fois),
  sort inconnu compté comme un échec, erreur antérieure à l'envoi rendue ; au N-ième, suspension posée d'avance. N et
  la durée viennent de la politique de verrouillage de l'annuaire, réglée par l'administrateur.
- Pas de nouvel envoi au serveur de secours après une coupure pendant la vérification.
- Mot de passe fait d'espaces, ou avec le caractère nul : refusé avant tout échange.
- Départ et retour Microsoft comptés par adresse IP.
"""

import datetime as dt
from unittest import mock

from django.test import Client, SimpleTestCase, TestCase, override_settings

from accounts import directory, oidc, services
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, OIDC, fournisseur, serveur_ldap_factice
from core import timeutils
from core.models import Agent, ModeConnexion, Parametres, TentativeConnexion
from core.tests.fabriques import connecter, creer_agent

REFUS = "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe."


def regler_politique(seuil, fenetre=None):
    reglages = Parametres.charger()
    reglages.annuaire_seuil_verrouillage = seuil
    reglages.annuaire_fenetre_verrouillage = fenetre
    reglages.save(update_fields=["annuaire_seuil_verrouillage", "annuaire_fenetre_verrouillage"])


@override_settings(**LDAP)
class BudgetDeLAnnuaire(TestCase):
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

    def test_politique_de_l_annuaire(self):
        cas = [((None, None), (3, 30)), ((0, None), (3, 30)), ((1, 10), (1, 30)), ((2, 10), (1, 30)),
               ((3, 10), (1, 30)), ((4, 10), (2, 30)), ((5, 40), (3, 45)), ((10, 60), (3, 65))]
        for (seuil, fenetre), attendu in cas:
            with self.subTest(seuil=seuil, fenetre=fenetre):
                regler_politique(seuil, fenetre)
                self.assertEqual(services.politique_annuaire(), attendu)

    def test_echec_compte_avant_l_envoi_avec_un_bail(self):
        vu = {}

        def annuaire(*_args):
            frais = Agent.objects.get(pk=self.agent.pk)
            vu["echecs"], vu["bloque"] = frais.echecs_annuaire, frais.annuaire_bloque_jusqua
            return directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.assertContains(self.essai(), REFUS)
        self.assertEqual(vu["echecs"], 1)
        self.assertGreater(vu["bloque"], timeutils.now())
        self.assertLessEqual(vu["bloque"], timeutils.now() + services.BAIL_ANNUAIRE)
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.echecs_connexion), (1, 0))
        self.assertIsNone(agent.annuaire_bloque_jusqua)  # bail levé après l'échange

    def test_un_seul_essai_a_la_fois(self):
        Agent.objects.filter(pk=self.agent.pk).update(
            annuaire_bloque_jusqua=timeutils.now() + dt.timedelta(seconds=10), echecs_annuaire=1)
        with mock.patch.object(directory, "authentifier") as annuaire:
            self.assertContains(self.essai("Annuaire-1"), REFUS)
        annuaire.assert_not_called()
        self.assertEqual(self.relu().echecs_annuaire, 1)

    def test_sort_inconnu_compte_erreur_avant_envoi_rendue(self):
        cas = [(directory.Resultat(directory.INDISPONIBLE, compte=True), 1),
               (directory.Resultat(directory.INDISPONIBLE), 0),
               (directory.Resultat(directory.MAL_CONFIGURE), 0),
               (directory.Resultat(directory.INTROUVABLE), 0)]
        for resultat, attendu in cas:
            with self.subTest(resultat=resultat):
                Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=0, annuaire_bloque_jusqua=None)
                with mock.patch.object(directory, "authentifier", return_value=resultat):
                    self.assertContains(self.essai(), REFUS)
                self.assertEqual(self.relu().echecs_annuaire, attendu)
                self.assertIsNone(self.agent.annuaire_bloque_jusqua)

    def test_succes_remet_a_zero(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=1)
        reponse = self.essai("Annuaire-1")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(self.relu().echecs_annuaire, 0)

    def test_nieme_mot_de_passe_suspension_posee_d_avance(self):
        regler_politique(4, 10)  # N = 2, 30 minutes
        vu = []

        def annuaire(*_args):
            vu.append(Agent.objects.get(pk=self.agent.pk).annuaire_bloque_jusqua)
            return directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()
            self.essai()
            self.essai()  # suspendu : rien n'est envoyé
        self.assertEqual(len(vu), 2)
        self.assertGreater(vu[1], timeutils.now() + dt.timedelta(minutes=29))  # posée AVANT l'envoi
        agent = self.relu()
        self.assertEqual(agent.echecs_annuaire, 0)  # nouvelle période après la suspension
        self.assertGreater(agent.annuaire_bloque_jusqua, timeutils.now() + dt.timedelta(minutes=29))

    def test_seuil_abaisse_entre_deux_essais_applique_aussitot(self):
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=2)  # 2 partis sous N = 3
        regler_politique(4, 10)  # N = 2 : l'annuaire verrouille au 4e
        envoyes = []

        def annuaire(*_args):
            envoyes.append(1)
            return directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()
            self.essai()
        self.assertEqual(len(envoyes), 0)  # le compteur est déjà au nouveau N : suspension sans rien envoyer
        agent = self.relu()
        self.assertEqual(agent.echecs_annuaire, 0)
        self.assertGreater(agent.annuaire_bloque_jusqua, timeutils.now() + dt.timedelta(minutes=29))

    def test_nieme_mot_de_passe_accepte_suspension_levee(self):
        regler_politique(3, 10)  # N = 1
        reponse = self.essai("Annuaire-1")
        self.assertEqual(reponse.status_code, 302)
        agent = self.relu()
        self.assertEqual(agent.echecs_annuaire, 0)
        self.assertIsNone(agent.annuaire_bloque_jusqua)

    def test_suspension_levee_pendant_l_echange_reposee(self):
        regler_politique(3, 10)  # N = 1 : ce mot de passe est le N-ième

        def annuaire(*_args):
            Agent.objects.filter(pk=self.agent.pk).update(annuaire_bloque_jusqua=None)  # « Débloquer »
            return directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.essai()
        self.assertGreater(self.relu().annuaire_bloque_jusqua, timeutils.now() + dt.timedelta(minutes=29))

    def test_compte_relie_ailleurs_pendant_l_echange_non_touche_et_refuse(self):
        def annuaire(*_args):
            Agent.objects.filter(pk=self.agent.pk).update(identifiant_externe="autre", echecs_annuaire=0,
                                                          annuaire_bloque_jusqua=None)
            return directory.Resultat(directory.OK, GUID, "Jean")

        with mock.patch.object(directory, "authentifier", side_effect=annuaire):
            self.assertContains(self.essai("Annuaire-1"), REFUS)
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (0, None))

    def test_compte_desactive_avant_l_envoi_rien_ne_part(self):
        with mock.patch.object(services, "_prendre_bail_annuaire", wraps=services._prendre_bail_annuaire), \
                mock.patch.object(directory, "authentifier") as annuaire:
            Agent.objects.filter(pk=self.agent.pk).update(identifiant_externe="autre")
            self.agent.identifiant_externe = GUID  # compte lu avant le changement
            self.assertEqual(services._prendre_bail_annuaire(self.agent), None)
        annuaire.assert_not_called()

    def test_echec_sur_l_appareil_reconnu_compte_pour_l_appareil(self):
        from accounts import appareils

        with mock.patch.object(appareils, "reconnu", return_value=True), \
                mock.patch.object(appareils, "noter_echec") as noter, \
                mock.patch.object(directory, "authentifier",
                                  return_value=directory.Resultat(directory.MAUVAIS_MOT_DE_PASSE, compte=True)):
            avant = TentativeConnexion.objects.count()
            self.essai()
        noter.assert_called_once()
        self.assertEqual(TentativeConnexion.objects.count(), avant)

    def test_codes_faux_sans_effet_sur_le_budget_de_l_annuaire(self):
        from accounts import totp

        self.agent.totp_secret = totp.generate_secret()
        self.agent.totp_confirme_le = timeutils.now()
        self.agent.save()
        client = Client()
        reponse = client.post("/connexion/", {"email": "jean@ex.fr", "mot_de_passe": "Annuaire-1"})
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)
        client.post("/connexion/code/", {"code": "000000"})
        agent = self.relu()
        self.assertEqual((agent.echecs_connexion, agent.echecs_annuaire), (1, 0))

    def test_debloquer_rend_un_seul_essai(self):
        Agent.objects.filter(pk=self.agent.pk).update(
            echecs_annuaire=0, annuaire_bloque_jusqua=timeutils.now() + dt.timedelta(minutes=30))
        services.debloquer(self.agent)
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

    def test_debloquer_ne_touche_pas_un_echange_en_cours(self):
        bail = timeutils.now() + dt.timedelta(seconds=30)
        Agent.objects.filter(pk=self.agent.pk).update(echecs_annuaire=1, annuaire_bloque_jusqua=bail)
        services.debloquer(self.agent)
        agent = self.relu()
        self.assertEqual((agent.echecs_annuaire, agent.annuaire_bloque_jusqua), (1, bail))

    def test_mot_de_passe_impossible_refuse_avant_tout_echange(self):
        for mot_de_passe in ("   ", "\t \n"):
            with self.subTest(repr(mot_de_passe)), mock.patch.object(directory, "_serveur") as serveur:
                resultat = directory.authentifier("jean@ex.fr", mot_de_passe, GUID)
                self.assertEqual((resultat.statut, resultat.compte), (directory.MAUVAIS_MOT_DE_PASSE, False))
                serveur.assert_not_called()
                self.assertContains(self.essai(mot_de_passe), REFUS)
                serveur.assert_not_called()
        self.assertEqual(self.relu().echecs_annuaire, 0)  # rien n'est parti : rien ne compte
        with mock.patch.object(directory, "_serveur") as serveur:
            self.assertEqual(directory.authentifier("jean@ex.fr", "Annu\x00aire-1", GUID).statut,
                             directory.MAUVAIS_MOT_DE_PASSE)
            reponse = self.essai("Annu\x00aire-1")  # refusé dès le formulaire
        serveur.assert_not_called()
        self.assertEqual(reponse.status_code, 200)

    def test_fiche_du_collegue_montre_la_suspension_de_l_annuaire(self):
        Agent.objects.filter(pk=self.agent.pk).update(
            annuaire_bloque_jusqua=timeutils.now() + dt.timedelta(minutes=30))
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(f"/administration/collegues/{self.agent.uuid}/")
        self.assertContains(page, "Connexion suspendue")
        self.assertContains(page, "la suspension vaut sur tous ses appareils")


@override_settings(**{**LDAP, "SENIORS_LDAP_URI": "ldaps://dc01.ex.fr ldaps://dc02.ex.fr"})
class ServeurDeSecours(SimpleTestCase):
    def _authentifier(self, connexion, chercher=None):
        serveurs = []

        def serveur(uri):
            serveurs.append(uri)
            return uri

        trouve = (directory.Resultat(directory.TROUVE, GUID, "Jean"), "cn=Jean,dc=ex,dc=fr")
        with mock.patch.object(directory, "_serveur", side_effect=serveur), \
                mock.patch.object(directory, "_chercher", side_effect=chercher or (lambda *_: trouve)), \
                mock.patch.object(directory, "_connexion", return_value=connexion):
            return directory.authentifier("jean@ex.fr", "Annuaire-1", GUID), serveurs

    def test_coupure_apres_l_envoi_pas_de_nouvel_essai(self):
        connexion = mock.Mock(closed=False)
        connexion.bind.side_effect = OSError("connexion coupée")
        resultat, serveurs = self._authentifier(connexion)
        self.assertEqual((resultat.statut, resultat.compte), (directory.INDISPONIBLE, True))
        self.assertEqual(serveurs, ["ldaps://dc01.ex.fr"])
        connexion.bind.assert_called_once()

    def test_panne_avant_l_envoi_serveur_de_secours_essaye(self):
        def chercher(serveur, _login):
            if serveur == "ldaps://dc01.ex.fr":
                raise OSError("injoignable")
            return directory.Resultat(directory.TROUVE, GUID, "Jean"), "cn=Jean,dc=ex,dc=fr"

        connexion = mock.Mock(closed=False)
        connexion.bind.return_value = True
        resultat, serveurs = self._authentifier(connexion, chercher)
        self.assertEqual(resultat.statut, directory.OK)
        self.assertEqual(serveurs, ["ldaps://dc01.ex.fr", "ldaps://dc02.ex.fr"])

    def test_poignee_de_main_ratee_ne_compte_pas(self):
        connexion = mock.Mock(closed=False)
        connexion.open.side_effect = OSError("certificate verify failed")
        resultat, serveurs = self._authentifier(connexion)
        self.assertEqual((resultat.statut, resultat.compte), (directory.INDISPONIBLE, False))
        self.assertEqual(len(serveurs), 2)  # rien n'est parti : le secours est essayé
        connexion.bind.assert_not_called()

    def test_refus_de_l_annuaire_compte(self):
        connexion = mock.Mock(closed=False, result={"result": 49})
        connexion.bind.return_value = False
        resultat, serveurs = self._authentifier(connexion)
        self.assertEqual((resultat.statut, resultat.compte), (directory.MAUVAIS_MOT_DE_PASSE, True))
        self.assertEqual(serveurs, ["ldaps://dc01.ex.fr"])


@override_settings(**OIDC)
class LimiteMicrosoftParAdresse(TestCase):
    def setUp(self):
        oidc.reset_state()
        patch = mock.patch.object(oidc, "http_get_json", side_effect=fournisseur)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(oidc.reset_state)

    def essais(self):
        return TentativeConnexion.objects.filter(objet=TentativeConnexion.Objet.MICROSOFT).count()

    def bloquer(self):
        TentativeConnexion.objects.bulk_create(
            [TentativeConnexion(ip="127.0.0.1", objet=TentativeConnexion.Objet.MICROSOFT) for _ in range(80)])

    def test_depart_et_retour_comptes(self):
        client = Client()
        self.assertEqual(client.get("/connexion/microsoft/").status_code, 302)
        self.assertEqual(self.essais(), 1)
        client.get("/connexion/microsoft/retour/", {"code": "abc", "state": "faux"})
        self.assertEqual(self.essais(), 2)

    def test_depart_refuse_au_dela_de_la_limite(self):
        self.bloquer()
        reponse = Client().get("/connexion/microsoft/")
        self.assertEqual(reponse.status_code, 429)
        self.assertContains(reponse, "Trop d’essais depuis cet appareil", status_code=429)

    def test_retour_refuse_au_dela_de_la_limite_tentative_perdue(self):
        client = Client()
        client.get("/connexion/microsoft/")
        tentative = client.session["oidc_tentative"]
        self.bloquer()
        with mock.patch.object(oidc, "echanger") as echanger:
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertEqual(reponse.status_code, 429)
        echanger.assert_not_called()
        self.assertNotIn("oidc_tentative", client.session)

    def test_reseau_de_la_collectivite_jamais_bloque(self):
        reglages = Parametres.charger()
        reglages.reseau_collectivite = "127.0.0.0/8"
        reglages.save(update_fields=["reseau_collectivite"])
        self.bloquer()
        self.assertEqual(Client().get("/connexion/microsoft/").status_code, 302)

    def test_limite_propre_a_microsoft(self):
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip="127.0.0.1") for _ in range(20)])
        self.assertEqual(Client().get("/connexion/microsoft/").status_code, 302)


@override_settings(**LDAP)
class ReglageParLAdministrateur(TestCase):
    def setUp(self):
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def donnees(self, **extra):
        return {"alerte_securite_email": "", "reseau_collectivite": "", **extra}

    def test_regle_dans_securite_des_connexions(self):
        page = self.client.get("/administration/parametres/securite/")
        self.assertContains(page, "Verrouillage de l’annuaire de la collectivité")
        self.assertContains(page, "après 3 mots de passe faux")
        reponse = self.client.post("/administration/parametres/securite/", self.donnees(
            annuaire_seuil_verrouillage="5", annuaire_fenetre_verrouillage="40"))
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(services.politique_annuaire(), (3, 45))

    def test_duree_exigee_avec_le_seuil(self):
        reponse = self.client.post("/administration/parametres/securite/", self.donnees(
            annuaire_seuil_verrouillage="5"))
        self.assertContains(reponse, "Indiquez aussi cette durée")
        self.assertIsNone(Parametres.charger().annuaire_seuil_verrouillage)

    def test_seuil_trop_bas_refuse(self):
        for seuil in ("1", "2"):
            with self.subTest(seuil):
                reponse = self.client.post("/administration/parametres/securite/", self.donnees(
                    annuaire_seuil_verrouillage=seuil, annuaire_fenetre_verrouillage="30"))
                self.assertContains(reponse, "trop bas")
        self.assertIsNone(Parametres.charger().annuaire_seuil_verrouillage)

    def test_reserve_a_l_administrateur(self):
        client = Client()
        connecter(client, creer_agent("responsable") if _profil_existe("responsable") else creer_agent())
        self.assertIn(client.get("/administration/parametres/securite/").status_code, (302, 403))

    def test_rappel_tant_que_la_regle_manque(self):
        self.assertContains(self.client.get("/administration/"), "La règle de verrouillage de l’annuaire")
        regler_politique(0)
        self.assertNotContains(self.client.get("/administration/"), "La règle de verrouillage de l’annuaire")

    def test_sans_annuaire_la_regle_n_est_ni_montree_ni_effacee(self):
        regler_politique(5, 40)
        with override_settings(SENIORS_LDAP_URI=""):
            self.assertNotContains(self.client.get("/administration/parametres/securite/"),
                                   "Verrouillage de l’annuaire")
            self.client.post("/administration/parametres/securite/", self.donnees())
            self.assertNotContains(self.client.get("/administration/"), "La règle de verrouillage de l’annuaire")
        self.assertEqual(Parametres.charger().annuaire_seuil_verrouillage, 5)


def _profil_existe(code):
    from core.models import ModeleDroits

    return ModeleDroits.objects.filter(code=code).exists()
