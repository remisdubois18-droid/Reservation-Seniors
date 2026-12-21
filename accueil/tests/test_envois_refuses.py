"""Chantier 20 (audit du 21 décembre 2026) : pointages hors connexion refusés (MET-02) et accueil après envoi
(DES-01).

- Le serveur donne une cause propre à chaque refus (séance annulée, pas commencée, droits, date limite dépassée…) et
  dit à la tablette de garder le pointage refusé ; « Réessayer » le traite de nouveau.
- Les envois refusés gardés par le serveur sont listés dans « Écarts hors connexion », avec les présences reçues et
  « Appliquer au pointage » (pour un agent qui peut pointer la séance) ou « Laisser de côté ».
"""

import datetime as dt
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import Client

from core.models import CorrectionPointage, EnvoiHorsConnexion, Evenement, FeuillePointage, Seance
from core.permissions import Droits
from core.services import pointage as services
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

MARDI = dt.date(2026, 11, 10)
JS = Path(settings.BASE_DIR) / "accueil" / "static" / "accueil" / "hors-connexion.js"


class Base(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.client = Client(enforce_csrf_checks=True)
        connecter(self.client, self.agent)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30))
        self.marie = creer_participant(prenom="Marie", nom="Colin")
        self.paul = creer_participant(prenom="Paul", nom="Petit")
        inscrire_direct(self.marie, self.seance)
        inscrire_direct(self.paul, self.seance)

    def _envoyer(self, presences, seance=None, id_client="abcdef0123456789", client=None):
        client = client or self.client
        jeton = client.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()["jeton"]
        corps = {"id_client": id_client, "seance": str((seance or self.seance).uuid),
                 "valide_le": self.maintenant.isoformat(),
                 "presences": {str(p.uuid): v for p, v in presences.items()}}
        return client.post("/accueil/hors-connexion/envoyer/", json.dumps(corps), content_type="application/json",
                           HTTP_X_CSRFTOKEN=jeton, HTTP_ACCEPT="application/json")

    def _a_14h05(self):
        """Quatre heures plus tard : la session d'avant a expiré, l'agent se reconnecte."""
        self.regler_heure(2026, 11, 10, 14, 5)
        connecter(self.client, self.agent)

    def _plus_tard(self):
        seance = creer_seance(self.seance.activite, date=MARDI, debut=(14, 0), fin=(15, 0))
        inscrire_direct(self.marie, seance)
        inscrire_direct(self.paul, seance)
        return seance


class CauseDuRefus(Base):
    def test_seance_pas_commencee_cause_propre_et_gardee(self):
        reponse = self._envoyer({self.marie: True}, seance=self._plus_tard()).json()
        self.assertEqual(reponse["issue"], "refuse")
        self.assertEqual(reponse["motif"], "pas_commencee")
        self.assertTrue(reponse["garder"])
        self.assertIn("pas encore commencé", reponse["message"])
        self.assertIn("Écarts hors connexion", reponse["message"])
        self.assertTrue(reponse["ecart"])

    def test_seance_annulee_cause_propre(self):
        Seance.objects.filter(pk=self.seance.pk).update(statut=Seance.Statut.ANNULEE)
        reponse = self._envoyer({self.marie: True}).json()
        self.assertEqual((reponse["issue"], reponse["motif"]), ("refuse", "annulee"))
        self.assertIn("Séance annulée", reponse["message"])

    def test_droits_cause_propre_et_gardee(self):
        sans_droit = creer_agent("agent", niveau_general="aucun")
        client = Client(enforce_csrf_checks=True)
        connecter(client, sans_droit)
        reponse = self._envoyer({self.marie: True}, client=client)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["motif"], "droits")
        self.assertTrue(reponse.json()["garder"])
        self.assertIn("vous ne pouvez pas pointer", reponse.json()["message"])

    def test_seance_inconnue(self):
        seance = self._plus_tard()
        uuid = seance.uuid
        seance.delete()
        self.seance.uuid = uuid
        reponse = self._envoyer({}, seance=self.seance)
        self.assertEqual(reponse.json()["motif"], "inconnue")

    def test_enregistre_ne_reste_pas_sur_la_tablette(self):
        reponse = self._envoyer({self.marie: True}).json()
        self.assertEqual(reponse["issue"], "applique")
        self.assertFalse(reponse["garder"])


class Reessayer(Base):
    def test_reessai_apres_le_debut_de_la_seance_enregistre(self):
        seance = self._plus_tard()
        self.assertEqual(self._envoyer({self.marie: True, self.paul: False}, seance=seance).json()["issue"], "refuse")
        self._a_14h05()
        reponse = self._envoyer({self.marie: True, self.paul: False}, seance=seance).json()
        self.assertEqual(reponse["issue"], "applique")
        self.assertEqual(EnvoiHorsConnexion.objects.count(), 1)  # même ligne, traitée de nouveau
        self.assertEqual(dict(FeuillePointage.objects.get(seance=seance).lignes
                              .values_list("participant__prenom", "present")), {"Marie": True, "Paul": False})

    def test_reessai_apres_laisse_de_cote_ne_l_applique_pas(self):
        seance = self._plus_tard()
        self._envoyer({self.marie: True}, seance=seance)
        envoi = EnvoiHorsConnexion.objects.get()
        self.client.post(f"/accueil/ecarts-hors-connexion/{envoi.uuid}/", {"choix": "laisser"},
                         HTTP_X_CSRFTOKEN=self.client.get("/accueil/hors-connexion/jeton/").json()["jeton"])
        self._a_14h05()
        reponse = self._envoyer({self.marie: True}, seance=seance).json()
        self.assertEqual(reponse["motif"], "laisse")
        self.assertFalse(reponse["garder"])
        self.assertFalse(FeuillePointage.objects.filter(seance=seance).exists())

    def test_script_garde_les_refus(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn("var TERMINEES = ['applique', 'identique', 'conflit', 'retenu', 'ecarte', 'repris'];", js)
        self.assertIn("marquerRefus(envoi.id_client", js)
        self.assertIn("'Réessayer'", js)
        self.assertIn("'Abandonner'", js)
        self.assertIn("!e.refus", js)

    def test_zone_des_refus_sur_les_pages(self):
        self.assertContains(self.client.get("/accueil/"), 'id="hc-refus"')


class ReessaiConcurrent(Base):
    def test_reessai_sur_un_envoi_laisse_de_cote_entre_temps_n_ecrit_rien(self):
        """Ligne verrouillée et relue avant tout pointage (relecture du chantier 20)."""
        from core.services import hors_connexion

        seance = self._plus_tard()
        self._envoyer({self.marie: True}, seance=seance)
        envoi = EnvoiHorsConnexion.objects.get()
        self._a_14h05()
        vrai = EnvoiHorsConnexion.objects.select_for_update

        def regle_entre_temps(*args, **kwargs):
            EnvoiHorsConnexion.objects.filter(pk=envoi.pk).update(resolu_le=self.maintenant)
            return vrai(*args, **kwargs)

        with mock.patch.object(EnvoiHorsConnexion.objects, "select_for_update", side_effect=regle_entre_temps):
            hors_connexion.recevoir(self.agent, Droits(self.agent), {
                "id_client": "abcdef0123456789", "seance": str(seance.uuid),
                "valide_le": self.maintenant.isoformat(), "presences": {str(self.marie.uuid): True}})
        self.assertFalse(FeuillePointage.objects.filter(seance=seance).exists())


class EcartsHorsConnexion(Base):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, self.agent)
        self.tard = self._plus_tard()
        self._envoyer({self.marie: True, self.paul: False}, seance=self.tard)
        self.envoi = EnvoiHorsConnexion.objects.get()
        self.url = f"/accueil/ecarts-hors-connexion/{self.envoi.uuid}/"

    def test_liste_des_envois_refuses(self):
        page = self.client.get("/accueil/ecarts-hors-connexion/")
        self.assertContains(page, "Envois refusés")
        self.assertContains(page, self.url)

    def test_presences_recues_et_cause(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Marie Colin")
        self.assertContains(page, "Paul Petit")
        self.assertContains(page, "pas encore commencé")
        self.assertNotContains(page, 'value="appliquer"')  # séance pas commencée : rien à appliquer

    def test_appliquer_au_pointage(self):
        self._a_14h05()
        self.assertContains(self.client.get(self.url), 'value="appliquer"')
        self.client.post(self.url, {"choix": "appliquer"})
        self.envoi.refresh_from_db()
        self.assertEqual(self.envoi.issue, "repris")
        self.assertEqual(self.envoi.resolu_par, self.agent)
        feuille = FeuillePointage.objects.get(seance=self.tard)
        self.assertEqual(feuille.source, "hors_connexion")
        self.assertEqual(dict(feuille.lignes.values_list("participant__prenom", "present")),
                         {"Marie": True, "Paul": False})
        self.assertTrue(Evenement.objects.filter(action="envoi_refuse_applique").exists())
        self.assertNotContains(self.client.get("/accueil/ecarts-hors-connexion/"), "Envois refusés")

    def test_appliquer_corrige_un_pointage_deja_valide(self):
        self._a_14h05()
        services.valider(creer_agent(), self.tard, {self.marie.pk: True, self.paul.pk: True})
        self.client.post(self.url, {"choix": "appliquer"})
        self.assertTrue(CorrectionPointage.objects.filter(participant=self.paul, avant=True, apres=False).exists())

    def test_appliquer_seance_annulee_refuse(self):
        self._a_14h05()
        Seance.objects.filter(pk=self.tard.pk).update(statut=Seance.Statut.ANNULEE)
        self.client.post(self.url, {"choix": "appliquer"})
        self.envoi.refresh_from_db()
        self.assertEqual(self.envoi.issue, "refuse")
        self.assertFalse(FeuillePointage.objects.exists())

    def test_seules_les_personnes_de_la_seance_sont_nommees(self):
        inconnue = creer_participant(prenom="Zoé", nom="Étrangère")
        donnees = dict(self.envoi.donnees)
        donnees["presences"] = {**donnees["presences"], str(inconnue.uuid): True}
        EnvoiHorsConnexion.objects.filter(pk=self.envoi.pk).update(donnees=donnees)
        page = self.client.get(self.url)
        self.assertContains(page, "Marie Colin")
        self.assertNotContains(page, "Étrangère")
        self.assertContains(page, "Personne inconnue")

    def test_laisser_de_cote(self):
        self.client.post(self.url, {"choix": "laisser"})
        self.envoi.refresh_from_db()
        self.assertEqual(self.envoi.issue, "refuse")
        self.assertIsNotNone(self.envoi.resolu_le)
        self.assertContains(self.client.get("/accueil/ecarts-hors-connexion/"), "laissé de côté")

    def test_agent_sans_droit_de_pointer_ni_liste_ni_application(self):
        autre = creer_agent("agent", niveau_general="aucun")
        client = Client()
        connecter(client, autre)
        self.assertNotContains(client.get("/accueil/ecarts-hors-connexion/"), self.url)
        self._a_14h05()
        connecter(client, autre)
        self.assertEqual(client.post(self.url, {"choix": "appliquer"}).status_code, 403)
        self.assertFalse(FeuillePointage.objects.exists())


class AccueilApresEnvoi(Base):
    def test_accueil_recharge_apres_un_envoi_enregistre(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn("window.location.reload()", js)
        self.assertIn("enregistre && !depart && !departEnCours && document.getElementById('seances-du-jour')", js)
