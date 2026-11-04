"""Lot 8 — Pointage hors connexion (section 10) et installation sur tablette."""

import datetime as dt
import json

from django.test import Client

from core.models import CorrectionPointage, EnvoiHorsConnexion, Evenement, FeuillePointage, Inscription
from core.services import hors_connexion
from core.services import pointage as services
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

MARDI = dt.date(2026, 11, 10)


class Base(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.client = Client(enforce_csrf_checks=True)
        connecter(self.client, self.agent)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30))
        self.marie = creer_participant(prenom="Marie", nom="Colin", email="marie@exemple.fr", telephone="06 12")
        self.paul = creer_participant(prenom="Paul", nom="Petit")
        inscrire_direct(self.marie, self.seance)
        inscrire_direct(self.paul, self.seance)

    def _jeton(self):
        return self.client.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()["jeton"]

    def _envoyer(self, presences, id_client="abcdef0123456789", seance=None, valide_le=None):
        corps = {
            "id_client": id_client,
            "seance": str((seance or self.seance).uuid),
            "valide_le": (valide_le or self.maintenant).isoformat(),
            "presences": {str(p.uuid): v for p, v in presences.items()},
        }
        return self.client.post("/accueil/hors-connexion/envoyer/", json.dumps(corps), content_type="application/json",
                                HTTP_X_CSRFTOKEN=self._jeton(), HTTP_ACCEPT="application/json")


class DonneesGardeesSurLAppareil(Base):
    def test_seances_du_jour_noms_et_prenoms_seulement(self):
        demain = creer_seance(creer_activite(), date=dt.date(2026, 11, 11))
        donnees = self.client.get("/accueil/hors-connexion/donnees/", HTTP_ACCEPT="application/json").json()
        self.assertEqual(donnees["jour"], "2026-11-10")
        self.assertEqual([s["uuid"] for s in donnees["seances"]], [str(self.seance.uuid)])
        inscrits = donnees["seances"][0]["inscrits"]
        self.assertEqual([(i["prenom"], i["nom"]) for i in inscrits], [("Marie", "Colin"), ("Paul", "Petit")])
        brut = json.dumps(donnees)
        self.assertNotIn("marie@exemple.fr", brut)
        self.assertNotIn("06 12", brut)
        self.assertNotIn(str(demain.uuid), brut)

    def test_intervenant_seulement_ses_seances(self):
        compte = creer_agent("intervenant")
        interv = creer_intervenant(compte=compte)
        sienne = creer_seance(creer_activite("Marche"), date=MARDI, debut=(11, 0), fin=(12, 0), intervenant=interv)
        client = Client()
        connecter(client, compte)
        donnees = client.get("/accueil/hors-connexion/donnees/", HTTP_ACCEPT="application/json").json()
        self.assertEqual([s["uuid"] for s in donnees["seances"]], [str(sienne.uuid)])

    def test_session_fermee_reponse_json(self):
        reponse = Client().get("/accueil/hors-connexion/donnees/", HTTP_ACCEPT="application/json")
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.json()["erreur"], "non_connecte")


class EnvoiDiffere(Base):
    def test_pointage_hors_connexion_envoye_au_retour(self):
        reponse = self._envoyer({self.marie: True, self.paul: False},
                                valide_le=self.maintenant - dt.timedelta(minutes=10))
        self.assertEqual(reponse.json()["issue"], "applique")
        feuille = FeuillePointage.objects.get()
        self.assertEqual(feuille.source, "hors_connexion")
        self.assertEqual(feuille.valide_le, self.maintenant - dt.timedelta(minutes=10))
        self.assertEqual(dict(feuille.lignes.values_list("participant__prenom", "present")),
                         {"Marie": True, "Paul": False})

    def test_envoi_repete_traite_une_seule_fois(self):
        self._envoyer({self.marie: True, self.paul: False})
        reponse = self._envoyer({self.marie: True, self.paul: False})
        self.assertEqual(reponse.json()["issue"], "applique")
        self.assertEqual(EnvoiHorsConnexion.objects.count(), 1)
        self.assertEqual(FeuillePointage.objects.count(), 1)

    def test_csrf_obligatoire(self):
        reponse = self.client.post("/accueil/hors-connexion/envoyer/", "{}", content_type="application/json")
        self.assertEqual(reponse.status_code, 403)

    def test_inscrit_entre_temps_present_par_defaut_et_retire_ignore(self):
        nouveau = creer_participant()
        inscrire_direct(nouveau, self.seance)
        Inscription.objects.filter(participant=self.paul).update(statut="retire")
        self._envoyer({self.marie: False, self.paul: False})
        lignes = dict(FeuillePointage.objects.get().lignes.values_list("participant", "present"))
        self.assertEqual(lignes, {self.marie.pk: False, nouveau.pk: True})

    def test_deja_valide_ailleurs_identique(self):
        services.valider(creer_agent(), self.seance, {self.paul.pk: False})
        self.assertEqual(self._envoyer({self.marie: True, self.paul: False}).json()["issue"], "identique")

    def test_deja_valide_ailleurs_avec_ecart_les_deux_gardees_l_agent_choisit(self):
        autre = creer_agent(nom="Claire Fabre")
        services.valider(autre, self.seance, {self.paul.pk: True})
        reponse = self._envoyer({self.marie: True, self.paul: False}).json()
        self.assertEqual(reponse["issue"], "conflit")
        envoi = EnvoiHorsConnexion.objects.get()
        self.assertEqual(envoi.donnees["ecart"], [[self.paul.pk, True, False]])
        self.assertTrue(Evenement.objects.filter(action="pointage_hors_connexion_ecart").exists())
        # Le pointage validé n'est pas modifié tant que l'agent n'a pas choisi.
        self.assertTrue(FeuillePointage.objects.get().lignes.get(participant=self.paul).present)
        page = self.client.get(reponse["ecart"])
        self.assertContains(page, "Paul Petit")
        self.assertContains(page, "Retenir la version de cet appareil")
        self.client.post(reponse["ecart"], {"choix": "appareil", "csrfmiddlewaretoken": self._jeton()})
        envoi.refresh_from_db()
        self.assertEqual(envoi.issue, "retenu")
        self.assertFalse(FeuillePointage.objects.get().lignes.get(participant=self.paul).present)
        self.assertTrue(CorrectionPointage.objects.filter(participant=self.paul, avant=True, apres=False).exists())

    def test_ecart_garder_la_version_validee(self):
        services.valider(creer_agent(), self.seance, {self.paul.pk: True})
        self._envoyer({self.marie: True, self.paul: False})
        envoi = EnvoiHorsConnexion.objects.get()
        hors_connexion.resoudre(self.agent, envoi, retenir_appareil=False)
        envoi.refresh_from_db()
        self.assertEqual(envoi.issue, "ecarte")
        self.assertTrue(FeuillePointage.objects.get().lignes.get(participant=self.paul).present)
        self.assertContains(self.client.get("/accueil/ecarts-hors-connexion/"), "Aucun écart à régler")

    def test_seance_pas_commencee_refusee(self):
        plus_tard = creer_seance(creer_activite(), date=MARDI, debut=(14, 0), fin=(15, 0))
        self.assertEqual(self._envoyer({}, seance=plus_tard).json()["issue"], "refuse")
        self.assertFalse(FeuillePointage.objects.exists())

    def test_seance_d_un_autre_secteur_refusee(self):
        compte = creer_agent("intervenant")
        client = Client(enforce_csrf_checks=True)
        connecter(client, compte)
        jeton = client.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()["jeton"]
        corps = {"id_client": "zzzzzzzz1111", "seance": str(self.seance.uuid), "valide_le": self.maintenant.isoformat(),
                 "presences": {}}
        reponse = client.post("/accueil/hors-connexion/envoyer/", json.dumps(corps), content_type="application/json",
                              HTTP_X_CSRFTOKEN=jeton)
        self.assertEqual(reponse.status_code, 400)

    def test_envoi_mal_forme(self):
        reponse = self.client.post("/accueil/hors-connexion/envoyer/", "pas du json", content_type="application/json",
                                   HTTP_X_CSRFTOKEN=self._jeton())
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(self._envoyer({}, id_client="court").status_code, 400)


class Installation(Base):
    def test_page_hors_connexion(self):
        self.assertContains(self.client.get("/accueil/hors-connexion/"), 'id="hors-connexion"')

    def test_service_worker_configure(self):
        contenu = Client().get("/sw.js").content.decode()
        self.assertIn('"/accueil/hors-connexion/"', contenu)
        self.assertIn("/static/accueil/hors-connexion.js", contenu)
        self.assertIn('"version": "', contenu)

    def test_script_hors_connexion_sur_toutes_les_pages(self):
        reponse = self.client.get("/accueil/")
        self.assertContains(reponse, "accueil/hors-connexion.js")
        self.assertContains(reponse, 'data-sw="/sw.js"')
        self.assertContains(reponse, 'id="bandeau-hors-connexion"')
