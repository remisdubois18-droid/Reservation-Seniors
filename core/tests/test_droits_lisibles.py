"""Droits lisibles par l'administration (section 9) : « Qui peut faire quoi ? » dit la même chose que les règles."""

import datetime as dt

from django.test import Client, TestCase

from core.models import DroitSecteur, Inscription, ModeleDroits, Niveau
from core.permissions import Droits, reglages_differents, resume_reglages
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


class ResumeFideleAuxRegles(TestCase):
    """Pour chaque profil préréglé, le tableau et la classe Droits donnent la même réponse."""

    def test_droit_resume_conforme_pour_chaque_profil(self):
        activite = creer_activite("Gym douce")
        participant = creer_participant(email="marie@exemple.fr")
        for modele in ModeleDroits.objects.all():
            with self.subTest(profil=modele.code):
                agent = creer_agent(modele.code)
                if agent.seulement_ses_seances:
                    creer_intervenant(compte=agent)
                d = Droits(agent)
                resume = {ligne["cle"]: ligne["etat"] for ligne in resume_reglages(agent)}
                accorde = {"oui": True, "partiel": True, "non": False}
                attendus = {
                    "seances": d.peut_voir_activites() or d.restreint,
                    "pointage": agent.peut_pointer and (d.restreint or d.peut_lire_activite(activite)),
                    "ajout_sur_place": agent.peut_pointer and d.peut_voir_participants(),
                    "confirmer": not d.restreint and bool(d.activites_modifiables),
                    "participants": d.peut_voir_participants(),
                    "a_contacter": d.peut_voir_a_contacter(),
                    "renouvellement": d.peut_preparer_renouvellement(),
                    "coordonnees": d.peut_voir_coordonnees(participant) or (
                        agent.acces_coordonnees == "secteurs" and d.peut_voir_participants()),
                    "absences": d.peut_voir_absences(),
                    "statistiques": d.peut_voir_statistiques(),
                    "referentiels": d.peut_gerer_referentiels(),
                    "parametres": d.peut_gerer_parametres(),
                    "journal": d.peut_voir_journal(),
                    "comptes": d.peut_gerer_comptes(),
                    "donnees_personnelles": d.peut_gerer_donnees_personnelles(),
                }
                for cle, valeur in attendus.items():
                    self.assertEqual(accorde[resume[cle]], valeur, f"{modele.code} : {cle}")

    def test_pointage_seul_l_emporte_sur_les_autres_reglages(self):
        agent = creer_agent("intervenant", statistiques=True, comptes=True, participants=Niveau.MODIFICATION)
        resume = {ligne["cle"]: ligne["reponse"] for ligne in resume_reglages(agent)}
        self.assertEqual(resume["seances"], "Seulement celles qu’il anime")
        self.assertEqual(resume["pointage"], "Sur ses séances")
        for cle in ("participants", "coordonnees", "statistiques", "comptes", "absences"):
            self.assertEqual(resume[cle], "Non", cle)

    def test_exceptions_qui_ferment_tout(self):
        # Lecture générale, mais aucun accès sur les deux ensembles : ni pointage ni statistiques en réalité.
        from core.models import Ensemble

        creer_activite("Gym douce")
        agent = creer_agent("animateur", statistiques=True)
        for ensemble in Ensemble.objects.all():
            DroitSecteur.objects.create(agent=agent, ensemble=ensemble, niveau=Niveau.AUCUN)
        d = Droits(agent)
        self.assertFalse(d.activites_lisibles)
        resume = {ligne["cle"]: ligne["etat"] for ligne in resume_reglages(agent, 2)}
        self.assertEqual(resume["pointage"], "non")
        self.assertEqual(resume["statistiques"], "non")

    def test_compte_ajuste_reconnu(self):
        agent = creer_agent("agent")
        self.assertFalse(reglages_differents(agent))
        agent.statistiques = False
        agent.save()
        self.assertTrue(reglages_differents(agent))
        autre = creer_agent("agent")
        DroitSecteur.objects.create(agent=autre, activite=creer_activite(), niveau=Niveau.LECTURE)
        self.assertTrue(reglages_differents(autre))
        self.assertIn("exception", resume_reglages(autre, 1)[0]["reponse"])


class EcransDesDroits(TestCase):
    def setUp(self):
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_qui_peut_faire_quoi(self):
        reponse = self.client.get("/administration/profils/")
        self.assertContains(reponse, "Qui peut faire quoi ?")
        for modele in ModeleDroits.objects.all():
            self.assertContains(reponse, modele.nom)
        self.assertContains(reponse, "Seulement celles qu’il anime")
        self.assertContains(reponse, "Comptes et droits des collègues")

    def test_tache_visible_dans_je_veux(self):
        self.assertContains(self.client.get("/administration/"), "Voir qui peut faire quoi selon le profil")

    def test_liste_des_collegues_avec_leurs_droits(self):
        creer_activite("Gym douce")  # sans activité visible, les statistiques ne servent à rien
        animateur = creer_agent("animateur", nom="Julien Rey")
        animateur.statistiques = True
        animateur.save()
        reponse = self.client.get("/administration/collegues/")
        self.assertContains(reponse, "Julien Rey")
        self.assertContains(reponse, "Animateur (ajusté)")
        self.assertNotContains(reponse, "(ajusté) (ajusté)")
        self.assertContains(reponse, "Statistiques")

    def test_fiche_d_un_collegue_detaille_ses_droits(self):
        agent = creer_agent("animateur")
        reponse = self.client.get(f"/administration/collegues/{agent.uuid}/")
        self.assertContains(reponse, "Ceux du profil « Animateur »")
        self.assertContains(reponse, "Téléphone et e-mail des participants")

    def test_role_explique_a_l_ajout_d_un_collegue(self):
        reponse = self.client.get("/administration/collegues/ajouter/")
        self.assertContains(reponse, "Organise les activités au quotidien")
        self.assertContains(reponse, "Qui peut faire quoi avec chaque rôle ?")
        gestionnaire = ModeleDroits.objects.get(code="gestionnaire")
        recap = self.client.post("/administration/collegues/ajouter/", {
            "nom_complet": "Marc Durand", "email": "marc.durand@exemple.fr", "profil": gestionnaire.pk,
            "mode_connexion": "local"})
        self.assertContains(recap, "Coordonnées : toutes")
        self.assertNotContains(recap, "Comptes et droits")

    def test_refuse_sans_le_droit_des_comptes(self):
        client = Client()
        connecter(client, creer_agent("agent", comptes=False))
        self.assertEqual(client.get("/administration/profils/").status_code, 403)


class BoutonsModifierAnnulerVisibles(TestAvecHeure):
    """Une séance à venir se modifie ou s'annule depuis n'importe quel onglet ; pas une séance commencée."""

    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("agent"))

    def test_seance_a_venir(self):
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        reponse = self.client.get(f"/activites/seance/{seance.uuid}/")
        self.assertContains(reponse, "Modifier la séance")
        self.assertContains(reponse, f"/activites/seance/{seance.uuid}/annuler/")

    def test_seance_commencee(self):
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 30))
        inscrire_direct(creer_participant(), seance, Inscription.Statut.INSCRIT)
        reponse = self.client.get(f"/activites/seance/{seance.uuid}/?onglet=seance")
        self.assertNotContains(reponse, "Modifier la séance")
        self.assertContains(reponse, "ne peut plus être modifiée ni annulée")
