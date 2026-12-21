"""Règles sous concurrence et tâches de nuit (audit du 21 décembre 2026 : COD-08, MET-05 à MET-11).

Les tests « deux fils » lancent deux actions en même temps sur la base PostgreSQL de test (TransactionTestCase :
chaque fil a sa propre connexion et voit ce que l'autre a validé). Un point de rendez-vous (Barrier) fait que les
deux actions ont fini leurs vérifications avant que l'une n'écrive : sans verrou, les deux seraient acceptées ; avec
le verrou, la seconde attend la fin de la première (le rendez-vous expire alors au bout de quelques secondes).
"""

import contextlib
import datetime as dt
import threading
import time
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import connection, connections
from django.test import Client, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from core import timeutils, verrous
from core.models import (
    DroitSecteur,
    EnvoiHorsConnexion,
    Evenement,
    FeuillePointage,
    Inscription,
    Niveau,
    Parametres,
    Participant,
)
from core.models.parametres import parametres_en_memoire
from core.services import annee, conservation, pointage
from core.services import inscriptions as regles
from core.services import seances as services_seances
from core.tests.fabriques import (
    MAINTENANT,
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

S = Inscription.Statut
JEUDI = dt.date(2026, 11, 12)
ATTENTE_RENDEZ_VOUS = 3  # secondes


def rendez_vous_apres(fonction, barriere):
    """`fonction`, puis attente de l'autre fil (sans erreur si le rendez-vous expire : l'autre fil est bloqué)."""

    def enveloppe(*args, **kwargs):
        resultat = fonction(*args, **kwargs)
        with contextlib.suppress(threading.BrokenBarrierError):
            barriere.wait()
        return resultat

    return enveloppe


def en_parallele(*actions):
    """Lance chaque action dans son propre fil (sa propre connexion) ; renvoie leurs résultats ou exceptions."""
    resultats = [None] * len(actions)

    def lancer(rang, action):
        try:
            resultats[rang] = action()
        except Exception as erreur:  # noqa: BLE001 - le test regarde l'exception
            resultats[rang] = erreur
        finally:
            connection.close()

    fils = [threading.Thread(target=lancer, args=(rang, action)) for rang, action in enumerate(actions)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=60)
    return resultats


@contextlib.contextmanager
def verrou_tenu_ailleurs(nom):
    """Le verrou de la tâche `nom` tenu par une autre connexion (comme une autre exécution en cours)."""
    autre = connections.create_connection("default")
    try:
        with autre.cursor() as curseur:
            curseur.execute("SELECT pg_advisory_lock(%s)", [verrous._cle(nom)])
        yield
    finally:
        autre.close()


class HeureFigee:
    def setUp(self):
        super().setUp()
        patch = mock.patch("core.timeutils.now", return_value=MAINTENANT)
        patch.start()
        self.addCleanup(patch.stop)


class DeuxActionsEnMemeTemps(HeureFigee, TransactionTestCase):
    serialized_rollback = True  # garde les données posées par les migrations (profils, formules, e-mails)

    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.personne = creer_participant()
        # Deux activités différentes, deux séances qui se chevauchent (10 h – 11 h et 10 h 30 – 11 h 30).
        self.s1 = creer_seance(creer_activite(), date=JEUDI, debut=(10, 0), fin=(11, 0), capacite=1)
        self.s2 = creer_seance(creer_activite(), date=JEUDI, debut=(10, 30), fin=(11, 30), capacite=1)
        self.barriere = threading.Barrier(2, timeout=ATTENTE_RENDEZ_VOUS)

    def inscrite(self):
        return Inscription.objects.filter(participant=self.personne, statut=S.INSCRIT)

    def test_met05_inscriptions_simultanees_sur_deux_seances_qui_se_chevauchent(self):
        avec_rendez_vous = rendez_vous_apres(regles.verifier_inscription_possible, self.barriere)
        with mock.patch.object(regles, "verifier_inscription_possible", avec_rendez_vous):
            resultats = en_parallele(
                lambda: regles.inscrire(self.agent, self.personne, self.s1),
                lambda: regles.inscrire(self.agent, self.personne, self.s2),
            )
        refus = [r for r in resultats if isinstance(r, regles.Refus)]
        self.assertEqual(len(refus), 1, resultats)
        self.assertEqual(refus[0].code, "conflit")
        self.assertEqual(self.inscrite().count(), 1)

    def test_met05_passages_simultanes_depuis_deux_listes_d_attente(self):
        occupant1, occupant2 = creer_participant(), creer_participant()
        place1 = inscrire_direct(occupant1, self.s1)
        place2 = inscrire_direct(occupant2, self.s2)
        inscrire_direct(self.personne, self.s1, statut=S.EN_ATTENTE, position=1, attente_depuis=MAINTENANT)
        inscrire_direct(self.personne, self.s2, statut=S.EN_ATTENTE, position=1, attente_depuis=MAINTENANT)
        avec_rendez_vous = rendez_vous_apres(regles.motif_inegibilite, self.barriere)
        with mock.patch.object(regles, "motif_inegibilite", avec_rendez_vous):
            resultats = en_parallele(
                lambda: regles.retirer(self.agent, place1),
                lambda: regles.retirer(self.agent, place2),
            )
        self.assertFalse([r for r in resultats if isinstance(r, Exception)], resultats)
        # Une seule des deux places : la personne reste en attente sur l'autre séance.
        self.assertEqual(self.inscrite().count(), 1)
        self.assertEqual(Inscription.objects.filter(participant=self.personne, statut=S.EN_ATTENTE).count(), 1)

    def test_met05_confirmations_simultanees_sur_deux_seances_qui_se_chevauchent(self):
        c1 = inscrire_direct(self.personne, self.s1, statut=S.A_CONFIRMER)
        c2 = inscrire_direct(self.personne, self.s2, statut=S.A_CONFIRMER)
        collegue = creer_agent()
        avec_rendez_vous = rendez_vous_apres(regles.motif_inegibilite, self.barriere)
        with mock.patch.object(regles, "motif_inegibilite", avec_rendez_vous):
            resultats = en_parallele(
                lambda: regles.confirmer(self.agent, c1),
                lambda: regles.confirmer(collegue, c2),
            )
        refus = [r for r in resultats if isinstance(r, regles.Refus)]
        self.assertEqual([r.code for r in refus], ["conflit"], resultats)
        self.assertEqual(self.inscrite().count(), 1)

    def test_met10_corrections_simultanees_la_seconde_voit_l_ecart(self):
        seance = creer_seance(creer_activite(), date=MAINTENANT.date(), debut=(9, 0), fin=(10, 0))
        inscrire_direct(self.personne, seance)
        pointage.valider(self.agent, seance, {})
        collegue = creer_agent()
        version = str(FeuillePointage.objects.get(seance=seance).version)
        resultats = en_parallele(
            lambda: pointage.corriger(self.agent, seance, {self.personne.pk: False}, version_attendue=version),
            lambda: pointage.corriger(collegue, seance, {self.personne.pk: False}, version_attendue=version),
        )
        ecarts = [r for r in resultats if isinstance(r, pointage.ErreurPointage)]
        self.assertEqual([e.code for e in ecarts], ["ecart_version"], resultats)
        self.assertEqual(FeuillePointage.objects.get(seance=seance).version, int(version) + 1)

    def test_met09_bascule_chaque_fiche_enregistree_sans_attendre_la_fin(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        premiere, seconde = creer_participant(), creer_participant()
        vues_ailleurs = []
        desactiver = annee._desactiver_fiche

        def puis_regarder_depuis_une_autre_connexion(participant_id, *args):
            resultat = desactiver(participant_id, *args)
            if participant_id == seconde.pk:
                # Pendant la bascule, une autre connexion voit déjà la première fiche désactivée.
                vues_ailleurs.extend(en_parallele(lambda: Participant.objects.get(pk=premiere.pk).actif))
            return resultat

        with (
            mock.patch("core.timeutils.now", return_value=timeutils.aware(dt.datetime(2027, 1, 1, 0, 15))),
            mock.patch.object(annee, "_desactiver_fiche", puis_regarder_depuis_une_autre_connexion),
        ):
            rapport = annee.bascule_annuelle()
        self.assertEqual(vues_ailleurs, [False])
        self.assertEqual(rapport["fiches_desactivees"], 3)  # avec la personne créée pour les autres tests

    def test_met11_derniere_place_demandee_par_deux_personnes_en_meme_temps(self):
        autre = creer_participant()
        avec_rendez_vous = rendez_vous_apres(regles.verifier_inscription_possible, self.barriere)
        with mock.patch.object(regles, "verifier_inscription_possible", avec_rendez_vous):
            resultats = en_parallele(
                lambda: regles.inscrire(self.agent, self.personne, self.s1),
                lambda: regles.inscrire(creer_agent(), autre, self.s1),
            )
        self.assertFalse([r for r in resultats if isinstance(r, Exception)], resultats)
        # Une seule place : l'une est inscrite, l'autre passe en liste d'attente, jamais deux inscrites.
        self.assertEqual(sorted(r.statut for r in resultats), sorted([S.INSCRIT, S.EN_ATTENTE]))
        self.assertEqual(Inscription.objects.filter(seance=self.s1, statut=S.INSCRIT).count(), 1)
        self.assertEqual(Inscription.objects.get(seance=self.s1, statut=S.EN_ATTENTE).position, 1)

    def test_met11_meme_personne_inscrite_deux_fois_en_meme_temps(self):
        collegue = creer_agent()
        avec_rendez_vous = rendez_vous_apres(regles.motif_inegibilite, self.barriere)
        with mock.patch.object(regles, "motif_inegibilite", avec_rendez_vous):
            resultats = en_parallele(
                lambda: regles.inscrire(self.agent, self.personne, self.s1),
                lambda: regles.inscrire(collegue, self.personne, self.s1),
            )
        refus = [r for r in resultats if isinstance(r, regles.Refus)]
        self.assertEqual([r.code for r in refus], ["deja_inscrit"], resultats)
        self.assertEqual(Inscription.objects.filter(participant=self.personne, seance=self.s1).count(), 1)

    def test_met11_meme_envoi_hors_connexion_recu_deux_fois_en_meme_temps(self):
        from core.permissions import Droits
        from core.services import hors_connexion

        seance = creer_seance(creer_activite(), date=MAINTENANT.date(), debut=(9, 0), fin=(10, 0))
        inscrire_direct(self.personne, seance)
        corps = {"id_client": "envoi-double-0001", "seance": str(seance.uuid),
                 "valide_le": MAINTENANT.isoformat(), "presences": {str(self.personne.uuid): True}}
        # Rendez-vous une fois vérifié qu'aucun envoi de cet identifiant n'existe : les deux le traitent.
        avec_rendez_vous = rendez_vous_apres(hors_connexion._par_identifiant, self.barriere)
        with mock.patch.object(hors_connexion, "_par_identifiant", avec_rendez_vous):
            resultats = en_parallele(
                lambda: hors_connexion.recevoir(self.agent, Droits(self.agent), dict(corps)),
                lambda: hors_connexion.recevoir(self.agent, Droits(self.agent), dict(corps)),
            )
        self.assertFalse([r for r in resultats if isinstance(r, Exception)], resultats)
        self.assertEqual(resultats[0].pk, resultats[1].pk)
        self.assertEqual(EnvoiHorsConnexion.objects.filter(identifiant_client="envoi-double-0001").count(), 1)
        self.assertEqual(EnvoiHorsConnexion.objects.get().issue, EnvoiHorsConnexion.Issue.APPLIQUE)
        self.assertEqual(FeuillePointage.objects.filter(seance=seance).count(), 1)
        self.assertEqual(Evenement.objects.filter(action="pointage_hors_connexion_identique").count(), 0)

    def test_met08_cloture_des_listes_d_attente_lancee_deux_fois_en_meme_temps(self):
        passee = creer_seance(creer_activite(), date=dt.date(2026, 11, 9))
        for _ in range(3):
            inscrire_direct(creer_participant(), passee, statut=S.EN_ATTENTE)
        # Rendez-vous une fois les lignes lues : sans verrou, les deux passages les auraient toutes.
        avec_rendez_vous = rendez_vous_apres(regles.libelle_seance, self.barriere)
        with mock.patch.object(regles, "libelle_seance", avec_rendez_vous):
            resultats = en_parallele(regles.cloturer_seances_passees, regles.cloturer_seances_passees)
        self.assertEqual(sum(resultats), 3, resultats)
        self.assertEqual(Evenement.objects.filter(action="attente_videe").count(), 3)


class SansAttenteCroisee(HeureFigee, TransactionTestCase):
    """Deux actions qui touchent les mêmes fiches et séances, la seconde lancée pendant que la première travaille :
    les fiches étant prises au début, dans le même ordre, aucune ne bloque l'autre (PostgreSQL annulerait sinon
    l'une des deux avec « deadlock detected »)."""

    serialized_rollback = True

    def lancer(self, nom_lente, premiere, seconde):
        """`premiere` ralentie dans `nom_lente` (de regles) ; `seconde` démarre pendant ce temps."""
        pret = threading.Event()
        originale = getattr(regles, nom_lente)

        def ralentie(*args, **kwargs):
            if threading.current_thread().name == "premiere":
                pret.set()
                time.sleep(1.5)
            return originale(*args, **kwargs)

        def action1():
            threading.current_thread().name = "premiere"
            return premiere()

        def action2():
            pret.wait(5)
            return seconde()

        with mock.patch.object(regles, nom_lente, ralentie):
            return en_parallele(action1, action2)

    def test_met05_retrait_qui_fait_avancer_une_autre_liste_et_inscription(self):
        agent = creer_agent()
        q = creer_participant()  # identifiant plus petit que p
        p = creer_participant()
        y = creer_participant()
        s = creer_seance(creer_activite(), date=JEUDI, debut=(10, 0), fin=(11, 0), capacite=5)
        t = creer_seance(creer_activite(), date=JEUDI, debut=(10, 30), fin=(11, 30), capacite=1)
        r = creer_seance(creer_activite(), date=JEUDI, debut=(10, 30), fin=(11, 30), capacite=5)
        place_p = inscrire_direct(p, s)
        inscrire_direct(q, r)  # q a un conflit d'horaire : reste en attente sur t
        inscrire_direct(q, t, statut=S.EN_ATTENTE, position=1)
        inscrire_direct(p, t, statut=S.EN_ATTENTE, position=2)
        resultats = self.lancer("relancer_attentes",
                                lambda: regles.retirer(agent, place_p), lambda: regles.inscrire(agent, y, t))
        self.assertFalse([r for r in resultats if isinstance(r, Exception)], resultats)

    def test_met05_modification_de_seance_et_inscription(self):
        agent = creer_agent()
        occupant, q, y = creer_participant(), creer_participant(), creer_participant()
        s = creer_seance(creer_activite(), date=JEUDI, capacite=1)
        inscrire_direct(occupant, s)
        inscrire_direct(q, s, statut=S.EN_ATTENTE, position=1)
        resultats = self.lancer(
            "promouvoir",
            lambda: services_seances.modifier(agent, s, s.heure_debut, s.heure_fin, s.lieu, s.intervenant, 2),
            lambda: regles.inscrire(agent, y, s),
        )
        self.assertFalse([r for r in resultats if isinstance(r, Exception)], resultats)
        self.assertEqual(Inscription.objects.filter(seance=s, statut=S.INSCRIT).count(), 2)


class TachesDeNuit(TestAvecHeure):
    def test_cod08_une_etape_en_erreur_n_empeche_pas_les_suivantes(self):
        passee = creer_seance(creer_activite(), date=dt.date(2026, 11, 9))
        inscrire_direct(creer_participant(), passee, statut=S.EN_ATTENTE)
        sortie = StringIO()
        with (
            mock.patch("core.services.annee.bascule_due", side_effect=RuntimeError("panne simulée")),
            mock.patch.object(conservation, "appliquer", wraps=conservation.appliquer) as appliquer,
            self.assertLogs("seniors.taches", "ERROR") as journal_technique,
            self.assertRaises(CommandError) as erreur,
        ):
            call_command("taches_quotidiennes", stdout=sortie)
        # L'étape d'avant et celles d'après ont été faites.
        self.assertIn("Listes d'attente : 1 inscription(s)", sortie.getvalue())
        appliquer.assert_called_once()
        self.assertIn("bascule annuelle", str(erreur.exception))
        self.assertIn("panne simulée", "\n".join(journal_technique.output))

    def test_met08_taches_de_la_nuit_deja_en_cours(self):
        passee = creer_seance(creer_activite(), date=dt.date(2026, 11, 9))
        inscrire_direct(creer_participant(), passee, statut=S.EN_ATTENTE)
        sortie = StringIO()
        with verrou_tenu_ailleurs("taches_quotidiennes"):
            call_command("taches_quotidiennes", stdout=sortie)
        self.assertIn("tournent déjà", sortie.getvalue())
        self.assertEqual(Inscription.objects.filter(statut=S.EN_ATTENTE).count(), 1)
        self.assertFalse(Evenement.objects.filter(action="attente_videe").exists())
        # Le verrou relâché, la tâche suivante fait son travail.
        call_command("taches_quotidiennes", stdout=StringIO())
        self.assertFalse(Inscription.objects.filter(statut=S.EN_ATTENTE).exists())

    def test_met08_envoi_des_e_mails_deja_en_cours(self):
        sortie = StringIO()
        with (
            verrou_tenu_ailleurs("envoyer_emails"),
            mock.patch("core.management.commands.envoyer_emails.envoyer_file") as envoyer_file,
        ):
            call_command("envoyer_emails", stdout=sortie)
        self.assertIn("tourne déjà", sortie.getvalue())
        envoyer_file.assert_not_called()

    def test_met09_fiche_en_erreur_les_autres_basculent_puis_reprise(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        fiches = [creer_participant() for _ in range(3)]
        desactiver = annee._desactiver_fiche

        def en_panne_pour_la_deuxieme(participant_id, *args):
            if participant_id == fiches[1].pk:
                raise RuntimeError("panne simulée")
            return desactiver(participant_id, *args)

        self.regler_heure(2027, 1, 1, 0, 15)
        with (
            mock.patch.object(annee, "_desactiver_fiche", en_panne_pour_la_deuxieme),
            self.assertLogs("seniors.taches", "ERROR"),
        ):
            rapport = annee.bascule_annuelle()
        self.assertEqual(rapport, {"annee": 2027, "fiches_desactivees": 2, "inscriptions_annulees": 0,
                                   "fiches_en_erreur": 1})
        actives = set(Participant.objects.filter(actif=True).values_list("pk", flat=True))
        self.assertEqual(actives & {f.pk for f in fiches}, {fiches[1].pk})
        self.assertTrue(Evenement.objects.filter(action="bascule_fiche_en_erreur", participant=fiches[1]).exists())
        # L'année n'est pas notée : la nuit suivante reprend la fiche restante, sans retoucher les autres.
        self.assertTrue(annee.bascule_due())
        self.regler_heure(2027, 1, 2, 0, 15)
        rapport = annee.bascule_annuelle()
        self.assertEqual(rapport, {"annee": 2027, "fiches_desactivees": 1, "inscriptions_annulees": 0})
        self.assertFalse(annee.bascule_due())
        self.assertEqual(Evenement.objects.filter(action="fiche_desactivee").count(), 3)

    def test_met09_taches_de_la_nuit_en_erreur_si_une_fiche_n_a_pas_basculé(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        creer_participant()
        self.regler_heure(2027, 1, 1, 0, 15)
        with (
            mock.patch.object(annee, "_desactiver_fiche", side_effect=RuntimeError("panne simulée")),
            self.assertLogs("seniors.taches", "ERROR"),
            self.assertRaises(CommandError),
        ):
            call_command("taches_quotidiennes", stdout=StringIO())

    def test_met09_bascule_deja_en_cours(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        p = creer_participant()
        self.regler_heure(2027, 1, 1, 0, 15)
        with verrou_tenu_ailleurs("bascule_annuelle"), self.assertRaises(CommandError):
            call_command("bascule_annuelle", stdout=StringIO())
        p.refresh_from_db()
        self.assertTrue(p.actif)


class ParametresEnMemoire(TestAvecHeure):
    def lectures_des_parametres(self, requetes):
        return [q for q in requetes if '"core_parametres"' in q["sql"] and q["sql"].lstrip().startswith("SELECT")]

    def test_met06_une_seule_lecture_des_parametres_par_requete(self):
        agent = creer_agent()
        client = Client()
        connecter(client, agent)
        seance = creer_seance(creer_activite(), date=JEUDI, capacite=1)
        inscrire_direct(creer_participant(), seance)
        for rang in range(3):
            inscrire_direct(creer_participant(), seance, statut=S.EN_ATTENTE, position=rang + 1)
        p = creer_participant()
        with CaptureQueriesContext(connection) as requetes:
            reponse = client.post(f"/activites/seance/{seance.uuid}/inscrire/{p.uuid}/", {})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(Inscription.objects.get(participant=p).statut, S.EN_ATTENTE)
        self.assertEqual(len(self.lectures_des_parametres(requetes.captured_queries)), 1)

    def test_met06_relus_apres_enregistrement_et_copies_independantes(self):
        with parametres_en_memoire():
            premiere = Parametres.charger()
            premiere.seuil_absences = 42  # modifiée sans être enregistrée : la mémoire n'est pas touchée
            self.assertEqual(Parametres.charger().seuil_absences, 3)
            with CaptureQueriesContext(connection) as requetes:
                Parametres.charger()
            self.assertEqual(requetes.captured_queries, [])
            premiere.save()
            self.assertEqual(Parametres.charger().seuil_absences, 42)

    def test_met06_tous_les_champs_gardes_quels_qu_ils_soient(self):
        attendus = Parametres.objects.get(pk=1)
        with parametres_en_memoire():
            Parametres.charger()
            copie = Parametres.charger()
        for champ in Parametres._meta.concrete_fields:
            self.assertEqual(getattr(copie, champ.attname), getattr(attendus, champ.attname), champ.name)

    def test_met06_rien_n_est_garde_d_une_requete_a_l_autre(self):
        with parametres_en_memoire():
            self.assertEqual(Parametres.charger().seuil_absences, 3)
        Parametres.objects.filter(pk=1).update(seuil_absences=5)  # autre processus du serveur
        with parametres_en_memoire():
            self.assertEqual(Parametres.charger().seuil_absences, 5)


class EcartsHorsConnexion(TestAvecHeure):
    def envoi(self, seance, issue, **extra):
        return EnvoiHorsConnexion.objects.create(
            identifiant_client=f"id-{EnvoiHorsConnexion.objects.count():04d}-client", seance=seance,
            valide_sur_appareil_le=self.maintenant, issue=issue, donnees={"ecart": []}, **extra,
        )

    def test_met07_tri_en_base_et_sans_les_donnees_envoyees(self):
        Issue = EnvoiHorsConnexion.Issue
        animee = creer_activite("Gym douce")
        autre = creer_activite("Atelier numérique")
        animateur = creer_agent(peut_pointer=False)
        animateur.activites_animees.add(animee)
        client = Client()
        connecter(client, animateur)
        seance_animee = creer_seance(animee, date=dt.date(2026, 11, 9))
        seance_autre = creer_seance(autre, date=dt.date(2026, 11, 9))
        # Beaucoup d'envois réglés sur une activité qu'il n'anime pas, reçus après le sien : il voit quand même le sien.
        self.envoi(seance_animee, Issue.RETENU, resolu_le=self.maintenant)
        for _ in range(25):
            self.envoi(seance_autre, Issue.ECARTE, resolu_le=self.maintenant)
        self.envoi(seance_autre, Issue.CONFLIT)
        self.envoi(seance_animee, Issue.CONFLIT)
        self.envoi(seance_animee, Issue.APPLIQUE)
        with CaptureQueriesContext(connection) as requetes:
            reponse = client.get("/accueil/ecarts-hors-connexion/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual([e.seance for e in reponse.context["a_regler"]], [seance_animee])
        self.assertEqual([e.seance for e in reponse.context["regles"]], [seance_animee])
        lectures = [q["sql"] for q in requetes.captured_queries if '"core_envoihorsconnexion"' in q["sql"]]
        self.assertTrue(lectures)
        for sql in lectures:
            self.assertNotIn('"core_envoihorsconnexion"."donnees"', sql)
            self.assertIn('"core_envoihorsconnexion"."issue"', sql.split("WHERE", 1)[1])

    def test_met07_droit_pointage_mais_une_activite_non_lisible(self):
        Issue = EnvoiHorsConnexion.Issue
        visible = creer_activite("Gym douce")
        cachee = creer_activite("Atelier numérique")
        agent = creer_agent(peut_pointer=True)
        DroitSecteur.objects.create(agent=agent, activite=cachee, niveau=Niveau.AUCUN)
        client = Client()
        connecter(client, agent)
        self.envoi(creer_seance(visible, date=dt.date(2026, 11, 9)), Issue.CONFLIT)
        self.envoi(creer_seance(cachee, date=dt.date(2026, 11, 9)), Issue.CONFLIT)
        reponse = client.get("/accueil/ecarts-hors-connexion/")
        self.assertEqual([e.seance.activite for e in reponse.context["a_regler"]], [visible])


class CorrectionDePointage(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.client = Client()
        connecter(self.client, self.agent)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MAINTENANT.date(), debut=(9, 0), fin=(10, 0))
        self.marie = creer_participant(prenom="Marie", nom="Colin")
        inscrire_direct(self.marie, self.seance)
        pointage.valider(self.agent, self.seance, {})
        self.url = f"/accueil/pointage/{self.seance.uuid}/"

    def test_met10_version_comparee_sous_verrou(self):
        with self.assertRaises(pointage.ErreurPointage) as erreur:
            pointage.corriger(self.agent, self.seance, {self.marie.pk: False}, version_attendue="0")
        self.assertEqual(erreur.exception.code, "ecart_version")
        self.assertTrue(FeuillePointage.objects.get().lignes.get().present)

    def test_met10_correction_faite_ailleurs_pendant_la_confirmation(self):
        # L'agent a vu l'écart (version 1) et confirme ; entre-temps un autre appareil a encore corrigé.
        pointage.corriger(creer_agent(nom="Claire Fabre"), self.seance, {self.marie.pk: False})
        reponse = self.client.post(self.url, {f"etat-{self.marie.uuid}": "present", "version": "1",
                                              "ecart_vu": "1", "confirme": "1"})
        self.assertContains(reponse, "Pointage déjà validé sur un autre appareil")
        self.assertContains(reponse, 'name="version" value="2"')
        feuille = FeuillePointage.objects.get()
        self.assertEqual(feuille.version, 2)
        self.assertFalse(feuille.lignes.get().present)  # la correction de l'autre appareil n'est pas écrasée
        # En confirmant à nouveau (écart vu à la version 2), la saisie est enregistrée.
        self.client.post(self.url, {f"etat-{self.marie.uuid}": "present", "version": "2", "ecart_vu": "1",
                                    "confirme": "1"})
        self.assertTrue(FeuillePointage.objects.get().lignes.get().present)

    def test_met10_validation_faite_ailleurs_au_meme_moment(self):
        # Cette liste a été ouverte avant toute validation ; l'autre appareil valide entre la lecture et l'écriture.
        nouvelle = creer_seance(creer_activite(), date=MAINTENANT.date(), debut=(9, 0), fin=(10, 0))
        inscrire_direct(self.marie, nouvelle)
        url = f"/accueil/pointage/{nouvelle.uuid}/"
        lire = pointage.feuille_de
        appels = []

        def lue_juste_avant_la_validation_ailleurs(seance):
            appels.append(seance)
            if len(appels) == 1:  # première lecture : rien encore ; l'autre appareil valide aussitôt après
                pointage.valider(creer_agent(nom="Claire Fabre"), seance, {self.marie.pk: False})
                return None
            return lire(seance)

        with mock.patch.object(pointage, "feuille_de", lue_juste_avant_la_validation_ailleurs):
            reponse = self.client.post(url, {f"etat-{self.marie.uuid}": "present", "version": "",
                                             "confirme": "1"})
        self.assertContains(reponse, "Pointage déjà validé sur un autre appareil")
        self.assertFalse(lire(nouvelle).lignes.get().present)  # la validation de l'autre appareil reste
