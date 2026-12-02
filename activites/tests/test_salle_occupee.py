"""Salle déjà prise par une autre activité au même moment : alerte, choix de la personne, accord tracé."""

import datetime as dt

from django.test import Client

from core.models import Evenement, Seance
from core.services import seances as services_seances
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_lieu,
    creer_seance,
)

JEUDI = dt.date(2026, 11, 19)


class SalleOccupee(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent(nom="Claire Fabre")
        connecter(self.client, self.agent)
        self.salle = creer_lieu("Salle des Tilleuls")
        self.autre_salle = creer_lieu("Salle Bleue")
        self.chorale = creer_activite("Chorale", lieu_defaut=self.salle)
        self.yoga = creer_activite("Yoga", lieu_defaut=self.salle)
        self.occupante = creer_seance(self.chorale, date=JEUDI, debut=(10, 0), fin=(11, 0), lieu=self.salle)
        self.url = f"/activites/nouvelle-seance/{self.yoga.uuid}/"

    def donnees(self, **extra):
        return {"date": "2026-11-19", "heure_debut": "10:30", "heure_fin": "11:30", "lieu": self.salle.pk,
                "capacite": "15", **extra}

    def cle(self, lieu=None, debut=dt.time(10, 30), fin=dt.time(11, 30)):
        return services_seances.cle_salle(lieu or self.salle, debut, fin, JEUDI)

    def test_chevauchement_seulement(self):
        self.assertEqual(services_seances.salle_occupee(self.salle, JEUDI, dt.time(10, 30), dt.time(11, 30)),
                         [self.occupante])
        self.assertEqual(services_seances.salle_occupee(self.salle, JEUDI, dt.time(11, 0), dt.time(12, 0)), [])
        self.assertEqual(services_seances.salle_occupee(self.autre_salle, JEUDI, dt.time(10, 0), dt.time(11, 0)), [])
        self.occupante.statut = Seance.Statut.ANNULEE
        self.occupante.save()
        self.assertEqual(services_seances.salle_occupee(self.salle, JEUDI, dt.time(10, 0), dt.time(11, 0)), [])

    def test_creation_alerte_puis_accord_trace(self):
        page = self.client.post(self.url, self.donnees())
        self.assertContains(page, "la salle est déjà prise à ce moment")
        self.assertContains(page, "Chorale</a> de 10h00 à 11h00")
        self.assertEqual(Seance.objects.filter(activite=self.yoga).count(), 0)
        self.client.post(self.url, self.donnees(salle_confirmee=self.cle()))
        seance = Seance.objects.get(activite=self.yoga)
        evenement = Evenement.objects.get(action="salle_partagee")
        self.assertEqual(evenement.agent_libelle, "Claire Fabre")
        self.assertIn("Chorale", evenement.resume)
        self.assertEqual(evenement.seance, seance)
        self.assertContains(self.client.get(f"/activites/seance/{seance.uuid}/"), "Salle partagée")

    def test_autre_salle_choisie_sans_alerte(self):
        self.client.post(self.url, self.donnees(lieu=self.autre_salle.pk))
        self.assertTrue(Seance.objects.filter(activite=self.yoga, lieu=self.autre_salle).exists())
        self.assertFalse(Evenement.objects.filter(action="salle_partagee").exists())

    def test_accord_pour_une_autre_salle_ou_un_autre_horaire_ne_vaut_pas(self):
        creer_seance(self.chorale, date=JEUDI, debut=(10, 0), fin=(11, 0), lieu=self.autre_salle)
        page = self.client.post(self.url, self.donnees(lieu=self.autre_salle.pk, salle_confirmee=self.cle()))
        self.assertContains(page, "la salle est déjà prise à ce moment")
        page = self.client.post(self.url, self.donnees(heure_debut="10:15", salle_confirmee=self.cle()))
        self.assertContains(page, "la salle est déjà prise à ce moment")
        self.assertFalse(Seance.objects.filter(activite=self.yoga).exists())

    def test_seances_repetees(self):
        url = f"/activites/seances-repetees/{self.yoga.uuid}/"
        donnees = {"premier_jour": "2026-11-12", "dernier_jour": "2026-11-26", "heure_debut": "10:30",
                   "heure_fin": "11:30", "lieu": self.salle.pk, "capacite": "15"}
        recap = self.client.post(url, donnees)
        self.assertContains(recap, "la salle est déjà prise à ce moment")
        self.assertContains(recap, "Jeudi 19 novembre 2026 : ")
        self.client.post(url, {**donnees, "confirme": "1"})  # sans cocher : rien n'est créé
        self.assertFalse(Seance.objects.filter(activite=self.yoga).exists())
        cle = services_seances.cle_salle(self.salle, dt.time(10, 30), dt.time(11, 30), JEUDI)
        self.client.post(url, {**donnees, "confirme": "1", "salle_confirmee": cle})
        self.assertEqual(Seance.objects.filter(activite=self.yoga).count(), 3)
        self.assertEqual(Evenement.objects.filter(action="salle_partagee").count(), 1)

    def test_modification_vers_une_salle_prise(self):
        seance = creer_seance(self.yoga, date=JEUDI, debut=(10, 30), fin=(11, 30), lieu=self.autre_salle)
        url = f"/activites/seance/{seance.uuid}/modifier/"
        donnees = {"heure_debut": "10:30", "heure_fin": "11:30", "lieu": self.salle.pk, "capacite": "15"}
        recap = self.client.post(url, donnees)
        self.assertContains(recap, "la salle est déjà prise à ce moment")
        self.client.post(url, {**donnees, "confirme": "1"})
        seance.refresh_from_db()
        self.assertEqual(seance.lieu, self.autre_salle)
        self.client.post(url, {**donnees, "confirme": "1", "salle_confirmee": self.cle()})
        seance.refresh_from_db()
        self.assertEqual(seance.lieu, self.salle)
        self.assertTrue(Evenement.objects.filter(action="salle_partagee", seance=seance).exists())

    def test_modification_sans_changer_salle_ni_horaire_pas_de_nouvel_accord(self):
        seance = creer_seance(self.yoga, date=JEUDI, debut=(10, 30), fin=(11, 30), lieu=self.salle)
        url = f"/activites/seance/{seance.uuid}/modifier/"
        self.client.post(url, {"heure_debut": "10:30", "heure_fin": "11:30", "lieu": self.salle.pk,
                               "capacite": "30", "confirme": "1"})
        seance.refresh_from_db()
        self.assertEqual(seance.capacite, 30)
