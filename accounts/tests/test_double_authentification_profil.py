"""Double authentification réglable par profil : facultative seulement pour un profil limité au pointage, et
seulement tant que les droits réels du compte restent limités au pointage."""

from unittest import mock

from django.test import Client, TestCase, override_settings

from accounts import oidc
from accounts.tests.test_annuaire_microsoft import OID, OIDC, fournisseur, jeton
from core.models import (
    Agent,
    DroitSecteur,
    Ensemble,
    Evenement,
    ModeConnexion,
    ModeleDroits,
    Niveau,
    Parametres,
)
from core.permissions import acces_pointage_seul, double_authentification_exigee
from core.tests.fabriques import connecter, creer_agent

MDP = "Mot-de-passe-Solide-1"


def sans_double_authentification(code="animateur", reseau="127.0.0.0/8"):
    """Profil sans code ; par défaut, l'adresse du client de test (127.0.0.1) est dans le réseau de la collectivité."""
    ModeleDroits.objects.filter(code=code).update(double_authentification=False)
    Parametres.objects.update_or_create(pk=1, defaults={"reseau_collectivite": reseau})


class Regle(TestCase):
    def test_profils_de_depart(self):
        self.assertTrue(acces_pointage_seul(ModeleDroits.objects.get(code="animateur")))
        for code in ("agent", "administrateur", "gestionnaire"):
            with self.subTest(code):
                self.assertFalse(acces_pointage_seul(ModeleDroits.objects.get(code=code)))
        self.assertTrue(all(ModeleDroits.objects.values_list("double_authentification", flat=True)))

    def test_obligatoire_par_defaut(self):
        self.assertTrue(double_authentification_exigee(creer_agent("animateur")))

    def test_facultative_selon_les_droits_reels_du_compte(self):
        sans_double_authentification()
        self.assertFalse(double_authentification_exigee(creer_agent("animateur")))
        for droits in ({"participants": Niveau.LECTURE}, {"acces_coordonnees": "toutes"},
                       {"niveau_general": Niveau.MODIFICATION}, {"statistiques": True}, {"journal": True}):
            with self.subTest(droits):
                self.assertTrue(double_authentification_exigee(creer_agent("animateur", **droits)))
        avec_exception = creer_agent("animateur")
        DroitSecteur.objects.create(agent=avec_exception, ensemble=Ensemble.objects.first(),
                                    niveau=Niveau.MODIFICATION)
        self.assertTrue(double_authentification_exigee(avec_exception))
        sans_profil = creer_agent("animateur")
        sans_profil.profil = None
        self.assertTrue(double_authentification_exigee(sans_profil))


class ConnexionSansCode(TestCase):
    def setUp(self):
        sans_double_authentification()
        self.agent = creer_agent("animateur", email="lea@exemple.fr")
        self.client = Client()

    def _mot_de_passe(self):
        return self.client.post("/connexion/", {"email": "lea@exemple.fr", "mot_de_passe": MDP})

    def test_mot_de_passe_seul(self):
        self.assertRedirects(self._mot_de_passe(), "/accueil/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/accueil/").status_code, 200)
        self.assertTrue(Evenement.objects.filter(
            action="connexion", cible_agent=self.agent,
            resume="Connexion sans double authentification (profil « Animateur »)").exists())
        self.assertContains(self.client.get("/mon-compte/"), "Pas demandée pour votre profil")

    def test_mauvais_mot_de_passe_toujours_refuse(self):
        reponse = self.client.post("/connexion/", {"email": "lea@exemple.fr", "mot_de_passe": "faux"})
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")
        self.assertEqual(self.client.get("/accueil/").status_code, 302)

    def test_droits_elargis_session_fermee(self):
        self._mot_de_passe()
        Agent.objects.filter(pk=self.agent.pk).update(participants=Niveau.LECTURE)
        self.assertRedirects(self.client.get("/accueil/"), "/connexion/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/connexion/"), "Vos droits ont changé")
        reponse = self._mot_de_passe()
        self.assertRedirects(reponse, "/connexion/activation/", fetch_redirect_response=False)

    def test_profil_redevenu_obligatoire(self):
        self._mot_de_passe()
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=True)
        self.assertEqual(self.client.get("/accueil/").status_code, 302)

    def test_autres_profils_inchanges(self):
        creer_agent("gestionnaire", email="paul@exemple.fr")
        reponse = self.client.post("/connexion/", {"email": "paul@exemple.fr", "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/connexion/activation/", fetch_redirect_response=False)


@override_settings(**OIDC)
class CompteMicrosoftSansCode(TestCase):
    def setUp(self):
        oidc.reset_state()
        patch = mock.patch.object(oidc, "http_get_json", side_effect=fournisseur)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(oidc.reset_state)

    def test_connexion_microsoft_sans_code(self):
        sans_double_authentification()
        agent = Agent(email="ines@ex.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC,
                      identifiant_externe=OID)
        agent.appliquer_modele(ModeleDroits.objects.get(code="animateur"))
        agent.save()
        client = Client()
        client.get("/connexion/microsoft/")
        tentative = client.session["oidc_tentative"]
        with mock.patch.object(oidc, "http_post_form", return_value={"id_token": jeton(tentative["nonce"])}):
            reponse = client.get("/connexion/microsoft/retour/", {"code": "abc", "state": tentative["state"]})
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)


class ReglageDuProfil(TestCase):
    def setUp(self):
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def envoyer(self, code, double):
        modele = ModeleDroits.objects.get(code=code)
        donnees = {"nom": modele.nom, "description": modele.description, **modele.droits_dict()}
        donnees = {cle: valeur for cle, valeur in donnees.items() if valeur is not False}
        if double:
            donnees["double_authentification"] = "on"
        return self.client.post(f"/administration/profils/{code}/", donnees, follow=True)

    def test_facultative_pour_le_profil_animateur(self):
        creer_agent("animateur")
        reponse = self.envoyer("animateur", double=False)
        self.assertContains(reponse, "La double authentification, elle, vaut dès maintenant pour les comptes qui "
                                     "ont ce profil (1).")
        self.assertFalse(ModeleDroits.objects.get(code="animateur").double_authentification)
        self.assertTrue(Evenement.objects.filter(action="modele_droits_modifie").exists())
        page = self.client.get("/administration/profils/")
        self.assertContains(page, "Double authentification à la connexion")
        self.assertContains(page, "Pas demandée")

    def test_refusee_pour_un_profil_qui_voit_les_fiches(self):
        reponse = self.envoyer("gestionnaire", double=False)
        self.assertContains(reponse, "Ce profil a plus de droits que le pointage : la double authentification reste "
                                     "obligatoire.")
        self.assertTrue(ModeleDroits.objects.get(code="gestionnaire").double_authentification)

    def test_case_cochee_par_defaut_a_la_creation(self):
        page = self.client.get("/administration/profils/creer/?depuis=animateur")
        self.assertContains(page, "id=\"id_double_authentification\" checked")

    def test_fiche_du_compte(self):
        sans_double_authentification()
        agent = creer_agent("animateur")
        page = self.client.get(f"/administration/collegues/{agent.uuid}/")
        self.assertContains(page, "Pas demandée : son profil la rend facultative")
