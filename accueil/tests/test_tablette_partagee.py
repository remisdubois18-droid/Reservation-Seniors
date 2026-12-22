"""Tablettes partagées et pointage hors connexion (audit du 21 décembre 2026 : DRO-07, DRO-08, DRO-09, MET-01).

- DRO-08 : date limite signée donnée avec les données du jour ; un pointage fait sur la tablette après cette limite,
  reçu dans une autre session, n'est pas enregistré ; adresse IP et identifiant de l'appareil au journal.
- DRO-09, MET-01 : le pointage d'un collègue laissé sur la tablette peut être envoyé par l'agent connecté, à son nom,
  avec le jeton du collègue ; le collègue est noté au journal. La tablette ne l'efface jamais sans prévenir.
- DRO-07 : « Quitter » envoyé par fetch reçoit une réponse JSON ; la tablette n'est vidée qu'après cette réponse.
"""

import datetime as dt
import json
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.test import Client

from administration.forms import ParametresForm
from core import timeutils
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE
from core.models import EnvoiHorsConnexion, Evenement, FeuillePointage, Parametres
from core.services import hors_connexion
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


APPAREIL = "0123456789abcdef0123456789abcdef"


def heure(h, m=0, jour=MARDI):
    return timeutils.aware(dt.datetime.combine(jour, dt.time(h, m)))


class Base(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.claire = creer_agent(nom="Claire Fabre")
        self.bruno = creer_agent(nom="Bruno Martin")
        self.tablette_claire = self._client(self.claire)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30))
        self.marie = creer_participant(prenom="Marie", nom="Colin")
        self.paul = creer_participant(prenom="Paul", nom="Petit")
        inscrire_direct(self.marie, self.seance)
        inscrire_direct(self.paul, self.seance)

    def _client(self, agent):
        client = Client(enforce_csrf_checks=True, REMOTE_ADDR="192.0.2.10")
        connecter(client, agent)
        return client

    def _garder_session_active(self, client):
        session = client.session
        session[SESSION_ACTIVITE] = int(self.maintenant.timestamp())
        session.save()

    def _donnees(self, client, appareil=APPAREIL):
        return client.get(f"/accueil/hors-connexion/donnees/?appareil={appareil}",
                          HTTP_ACCEPT="application/json").json()

    def _envoyer(self, client, presences, valide_le, jeton="", id_client="abcdef0123456789", agent=None,
                 appareil=APPAREIL, seance=None):
        jeton_csrf = client.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()["jeton"]
        corps = {
            "id_client": id_client, "seance": str((seance or self.seance).uuid), "valide_le": valide_le.isoformat(),
            "presences": {str(p.uuid): v for p, v in presences.items()}, "jeton": jeton, "appareil": appareil,
        }
        if agent is not None:
            corps["agent"] = str(agent.uuid)
        return client.post("/accueil/hors-connexion/envoyer/", json.dumps(corps), content_type="application/json",
                           HTTP_X_CSRFTOKEN=jeton_csrf, HTTP_ACCEPT="application/json")


class DateLimiteSignee(Base):
    def test_limite_fin_de_la_derniere_seance_plus_la_marge(self):
        creer_seance(self.seance.activite, date=MARDI, debut=(14, 0), fin=(15, 30))
        donnees = self._donnees(self.tablette_claire)
        self.assertEqual(dt.datetime.fromisoformat(donnees["limite"]), heure(17, 30))
        contenu = hors_connexion.lire_jeton(donnees["jeton_limite"])
        self.assertEqual(contenu["a"], str(self.claire.uuid))
        self.assertEqual(contenu["j"], "2026-11-10")
        self.assertEqual(contenu["l"], int(heure(17, 30).timestamp()))
        self.assertEqual(contenu["d"], APPAREIL)
        self.assertEqual(donnees["agent"], str(self.claire.uuid))  # un ancien onglet d'un autre agent se masque
        limites = [dt.datetime.fromisoformat(s["limite"]) for s in donnees["seances"]]
        self.assertEqual(limites, [heure(12, 30), heure(17, 30)])  # chaque séance : sa fin plus la marge

    def test_marge_reglable_par_l_administrateur(self):
        Parametres.objects.update_or_create(pk=1, defaults={"marge_hors_reseau_heures": 0})
        donnees = self._donnees(self.tablette_claire)
        self.assertEqual(dt.datetime.fromisoformat(donnees["limite"]), heure(10, 30))

    def test_jamais_apres_la_fin_de_la_session(self):
        session = self.tablette_claire.session
        session[SESSION_CONNEXION_LE] = int((self.maintenant - dt.timedelta(hours=9, minutes=30)).timestamp())
        session.save()
        donnees = self._donnees(self.tablette_claire)
        self.assertEqual(dt.datetime.fromisoformat(donnees["limite"]), self.maintenant + dt.timedelta(minutes=30))
        self.assertEqual(settings.SESSION_COOKIE_AGE, 10 * 3600)

    def test_sans_seance_la_fin_de_la_session(self):
        self.seance.delete()
        donnees = self._donnees(self.tablette_claire)
        self.assertEqual(dt.datetime.fromisoformat(donnees["limite"]), self.maintenant + dt.timedelta(hours=10))

    def test_jeton_falsifie_illisible(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        contenu = hors_connexion.lire_jeton(jeton)
        contenu["l"] += 24 * 3600
        faux = signing.dumps(contenu, salt="autre", compress=False)
        self.assertIsNone(hors_connexion.lire_jeton(faux))
        self.assertIsNone(hors_connexion.lire_jeton(jeton[:-2] + "xx"))
        self.assertIsNone(hors_connexion.lire_jeton(None))
        self.assertIsNone(hors_connexion.lire_jeton("x" * 2000))


class PointageApresLaLimite(Base):
    def test_fait_apres_la_limite_recu_dans_une_autre_session_non_enregistre(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]  # limite : 12 h 30
        self.maintenant = heure(13, 0)
        nouvelle_session = self._client(self.claire)
        reponse = self._envoyer(nouvelle_session, {self.marie: True, self.paul: False}, heure(12, 45), jeton)
        self.assertEqual(reponse.json()["issue"], "refuse")
        self.assertEqual(reponse.json()["motif"], hors_connexion.APRES_FIN_DE_SESSION)
        self.assertIn("après la fin de la période sans réseau", reponse.json()["message"])
        self.assertFalse(FeuillePointage.objects.exists())
        envoi = EnvoiHorsConnexion.objects.get()  # gardé tel quel
        self.assertEqual(envoi.donnees["presences"], {str(self.marie.uuid): True, str(self.paul.uuid): False})
        evenement = Evenement.objects.get(action="pointage_hors_connexion_apres_fin")
        self.assertEqual(evenement.ip, "192.0.2.10")
        self.assertEqual(evenement.details["appareil"], "0123456789abcdef0123456789abcdef")

    def test_fait_avant_la_limite_recu_plus_tard_enregistre(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        self.maintenant = heure(16, 0)
        nouvelle_session = self._client(self.claire)
        reponse = self._envoyer(nouvelle_session, {self.marie: True, self.paul: False}, heure(10, 25), jeton)
        self.assertEqual(reponse.json()["issue"], "applique")
        self.assertTrue(FeuillePointage.objects.exists())

    def test_jeton_falsifie_ne_repousse_pas_la_limite(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        contenu = hors_connexion.lire_jeton(jeton)
        contenu["l"] += 48 * 3600
        faux = signing.dumps(contenu, salt="autre-sel", compress=False)
        self.maintenant = heure(20, 0)
        nouvelle_session = self._client(self.claire)
        reponse = self._envoyer(nouvelle_session, {self.marie: True}, heure(19, 0), faux)
        self.assertEqual(reponse.json()["motif"], hors_connexion.APRES_FIN_DE_SESSION)

    def test_sans_jeton_limite_fin_de_seance_plus_marge(self):
        self.maintenant = heure(13, 0)
        reponse = self._envoyer(self._client(self.claire), {self.marie: True}, heure(12, 31))
        self.assertEqual(reponse.json()["motif"], hors_connexion.APRES_FIN_DE_SESSION)

    def test_meme_session_que_le_jeton_accepte(self):
        """Réseau qui ne répond pas sur l'écran de pointage, en fin d'après-midi : la session ne s'est jamais
        terminée, le pointage est enregistré."""
        self.maintenant = heure(18, 0)
        self._garder_session_active(self.tablette_claire)
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]  # limite déjà passée (12 h 30)
        reponse = self._envoyer(self.tablette_claire, {self.marie: True}, heure(18, 0), jeton)
        self.assertEqual(reponse.json()["issue"], "applique")

    def test_jeton_d_un_autre_agent_refuse(self):
        jeton = self._donnees(self._client(self.bruno))["jeton_limite"]
        reponse = self._envoyer(self.tablette_claire, {self.marie: True}, self.maintenant, jeton)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["motif"], "jeton")
        self.assertFalse(EnvoiHorsConnexion.objects.exists())

    def test_jeton_d_un_autre_jour_ne_donne_pas_sa_limite(self):
        """Séance d'un autre jour pointée sur l'écran habituel, réseau qui ne répond pas : le jeton du jour ne
        refuse pas l'envoi ; la limite reste celle de la séance."""
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        mercredi = creer_seance(self.seance.activite, date=MARDI + dt.timedelta(days=1), debut=(9, 30), fin=(10, 30))
        inscrire_direct(self.marie, mercredi)
        self.maintenant = heure(9, 45, jour=mercredi.date)
        reponse = self._envoyer(self._client(self.claire), {self.marie: True}, self.maintenant, jeton,
                                seance=mercredi)
        self.assertEqual(reponse.json()["issue"], "applique")

    def test_seance_d_hier_pointee_tard_dans_la_meme_session_acceptee(self):
        hier = creer_seance(self.seance.activite, date=MARDI - dt.timedelta(days=1), debut=(9, 30), fin=(10, 30))
        inscrire_direct(self.marie, hier)
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        reponse = self._envoyer(self.tablette_claire, {self.marie: True}, self.maintenant, jeton, seance=hier)
        self.assertEqual(reponse.json()["issue"], "applique")

    def test_identifiant_repris_par_un_autre_agent_refuse(self):
        self._envoyer(self.tablette_claire, {self.marie: True, self.paul: True}, self.maintenant)
        reponse = self._envoyer(self._client(self.bruno), {self.marie: False}, self.maintenant)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["motif"], "identifiant")
        # Même envoi renvoyé par son auteur (réponse perdue) : la réponse déjà donnée.
        self.assertEqual(self._envoyer(self.tablette_claire, {self.marie: True}, self.maintenant).json()["issue"],
                         "applique")

    def test_ip_et_appareil_au_journal_pour_chaque_envoi(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        self._envoyer(self.tablette_claire, {self.marie: True}, self.maintenant, jeton)
        evenement = Evenement.objects.get(action="pointage_hors_connexion_recu")
        self.assertEqual(evenement.ip, "192.0.2.10")
        self.assertEqual(evenement.agent, self.claire)
        self.assertEqual(evenement.details["appareil"], "0123456789abcdef0123456789abcdef")
        self.assertEqual(evenement.details["issue"], "applique")

    def test_identifiant_d_appareil_mal_forme_refuse(self):
        reponse = self._envoyer(self.tablette_claire, {self.marie: True}, self.maintenant, appareil="<script>")
        self.assertEqual(reponse.status_code, 400)


class PointageDUnCollegue(Base):
    def test_envoye_par_l_agent_connecte_a_son_nom_collegue_au_journal(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        # Claire a pointé sans réseau puis quitté ; Bruno se connecte sur la même tablette et envoie à son nom.
        self.maintenant = heure(11, 0)
        tablette_bruno = self._client(self.bruno)
        reponse = self._envoyer(tablette_bruno, {self.marie: True, self.paul: False}, heure(10, 20), jeton,
                                agent=self.claire)
        self.assertEqual(reponse.json()["issue"], "applique")
        feuille = FeuillePointage.objects.get()
        self.assertEqual(feuille.valide_par, self.bruno)
        envoi = EnvoiHorsConnexion.objects.get()
        self.assertEqual(envoi.agent, self.bruno)
        self.assertEqual(envoi.donnees["agent_origine"]["nom"], "Claire Fabre")
        evenement = Evenement.objects.get(action="pointage_hors_connexion_recu")
        self.assertEqual(evenement.agent, self.bruno)
        self.assertEqual(evenement.details["agent_origine"], "Claire Fabre")
        self.assertIn("Claire Fabre", evenement.resume)

    def test_jeton_du_collegue_depuis_une_autre_tablette_refuse(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        reponse = self._envoyer(self._client(self.bruno), {self.marie: True}, self.maintenant, jeton,
                                agent=self.claire, appareil="fedcba9876543210fedcba9876543210")
        self.assertEqual(reponse.json()["motif"], "jeton")

    def test_jeton_du_collegue_d_un_autre_jour_refuse(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        mercredi = creer_seance(self.seance.activite, date=MARDI + dt.timedelta(days=1), debut=(9, 30), fin=(10, 30))
        inscrire_direct(self.marie, mercredi)
        self.maintenant = heure(9, 45, jour=mercredi.date)
        reponse = self._envoyer(self._client(self.bruno), {self.marie: True}, self.maintenant, jeton,
                                agent=self.claire, seance=mercredi)
        self.assertEqual(reponse.json()["motif"], "jeton")

    def test_sans_jeton_du_collegue_refuse_et_garde_sur_la_tablette(self):
        reponse = self._envoyer(self._client(self.bruno), {self.marie: True}, self.maintenant, agent=self.claire)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["motif"], "jeton")
        self.assertFalse(EnvoiHorsConnexion.objects.exists())

    def test_jeton_d_un_autre_que_le_collegue_annonce_refuse(self):
        jeton_bruno = self._donnees(self._client(self.bruno))["jeton_limite"]
        reponse = self._envoyer(self._client(self.bruno), {self.marie: True}, self.maintenant, jeton_bruno,
                                agent=self.claire)
        self.assertEqual(reponse.json()["motif"], "jeton")

    def test_agent_sans_droit_de_pointer_la_seance_refuse(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        sans_pointage = creer_agent("agent", nom="Anne Accueil", peut_pointer=False)
        reponse = self._envoyer(self._client(sans_pointage), {self.marie: True}, self.maintenant, jeton,
                                agent=self.claire)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["motif"], "droits")
        self.assertFalse(FeuillePointage.objects.exists())

    def test_apres_la_limite_du_collegue_refuse(self):
        jeton = self._donnees(self.tablette_claire)["jeton_limite"]
        self.maintenant = heure(14, 0)
        reponse = self._envoyer(self._client(self.bruno), {self.marie: True}, heure(13, 0), jeton,
                                agent=self.claire)
        self.assertEqual(reponse.json()["motif"], hors_connexion.APRES_FIN_DE_SESSION)


class QuitterParFetch(Base):
    def test_reponse_json_et_session_fermee(self):
        jeton = self.tablette_claire.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()
        reponse = self.tablette_claire.post("/connexion/deconnexion/", {"csrfmiddlewaretoken": jeton["jeton"]},
                                            HTTP_ACCEPT="application/json", HTTP_X_CSRFTOKEN=jeton["jeton"])
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json(), {"deconnecte": True})
        self.assertEqual(reponse["Clear-Site-Data"], '"cache"')
        apres = self.tablette_claire.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json")
        self.assertEqual(apres.status_code, 401)

    def test_formulaire_classique_toujours_redirige(self):
        jeton = self.tablette_claire.get("/accueil/hors-connexion/jeton/", HTTP_ACCEPT="application/json").json()[
            "jeton"]
        reponse = self.tablette_claire.post("/connexion/deconnexion/", {"csrfmiddlewaretoken": jeton})
        self.assertEqual(reponse.status_code, 302)


class Reglage(Base):
    def test_marge_dans_regler_les_parametres(self):
        self.assertIn("marge_hors_reseau_heures", ParametresForm.base_fields)
        admin = creer_agent("administrateur")
        page = self._client(admin).get("/administration/parametres/")
        self.assertContains(page, "marge après la fin de la séance")

    def test_marge_de_0_a_10_heures(self):
        donnees = {n: v for n, v in ParametresForm(instance=Parametres.charger()).initial.items() if v is not None}
        donnees["marge_hors_reseau_heures"] = 11
        form = ParametresForm(donnees, instance=Parametres.charger())
        self.assertFalse(form.is_valid())
        self.assertIn("marge_hors_reseau_heures", form.errors)


class PageDeLaTablette(Base):
    """Le JavaScript hors connexion n'a pas encore de tests automatiques en intégration continue : ces contrôles
    gardent les règles de sécurité de la tablette partagée (scénario complet : e2e/hors_connexion.js)."""

    def setUp(self):
        super().setUp()
        self.js = JS.read_text(encoding="utf-8")

    def test_la_file_d_envoi_n_est_jamais_effacee_a_la_deconnexion(self):
        self.assertNotIn("effacer(CLE_FILE)", self.js)

    def test_quitter_attend_la_reponse_du_serveur(self):
        self.assertIn("envoyerAvantDepart().then(deconnecterServeur).then(partirLocalement", self.js)
        self.assertIn("departSansReseau", self.js)
        self.assertIn("Verrouillez la tablette", self.js)

    def test_noms_masques_apres_la_date_limite(self):
        self.assertIn("depassee(d.limite)", self.js)

    def test_nom_de_l_agent_sur_la_page(self):
        page = self.tablette_claire.get("/accueil/")
        self.assertContains(page, 'data-agent-nom="Claire Fabre"')
        self.assertContains(page, 'id="hc-collegues"')
