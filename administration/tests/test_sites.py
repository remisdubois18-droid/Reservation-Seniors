"""Sites (niveau 1, avec adresse) et lieux (niveau 2, rattachés à un ou plusieurs sites)."""

import datetime as dt

from django.test import Client

from core.models import Activite, Ensemble, Lieu, ModeleEmail
from core.services import emails
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_lieu,
    creer_participant,
    creer_seance,
)


class SitesEtLieux(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.mda = Ensemble.objects.get(nom="Maison des Aînés")
        self.utv = Ensemble.objects.get(nom="Université du Temps de Vivre")
        self.mda.adresse = "12 rue des Tilleuls"
        self.mda.save()
        self.salle_mda = creer_lieu("Salle des Tilleuls", sites=[self.mda])
        self.amphi = creer_lieu("Amphithéâtre", sites=[self.utv])
        self.partagee = creer_lieu("Salle polyvalente", sites=[self.mda, self.utv])

    def test_ecran_sites_et_lieux(self):
        page = self.client.get("/administration/sites-et-lieux/")
        self.assertContains(page, "12 rue des Tilleuls")
        self.assertContains(page, "Salle polyvalente · partagé")
        self.assertContains(page, f"?site={self.mda.uuid}")
        formulaire = self.client.get(f"/administration/listes/lieux/nouveau/?site={self.utv.uuid}")
        self.assertEqual(formulaire.context["form"].initial["sites"], [self.utv])
        self.assertRedirects(self.client.get("/administration/listes/sites/"), "/administration/sites-et-lieux/")

    def test_un_lieu_a_au_moins_un_site(self):
        reponse = self.client.post("/administration/listes/lieux/nouveau/", {"nom": "Parc", "actif": "on"})
        self.assertContains(reponse, "Cochez au moins un site.")
        self.client.post("/administration/listes/lieux/nouveau/",
                         {"nom": "Parc", "sites": [self.mda.pk, self.utv.pk], "actif": "on"})
        self.assertEqual(set(Lieu.objects.get(nom="Parc").sites.all()), {self.mda, self.utv})

    def test_activite_lieux_du_site_seulement(self):
        page = self.client.get("/administration/activites/nouvelle/")
        self.assertContains(page, 'data-lieux-du-site="ensemble"')
        self.assertContains(page, f'data-sites="{self.mda.pk}"')
        envoi = {"nom": "Yoga", "ensemble": self.utv.pk, "lieu_defaut": self.salle_mda.pk, "capacite_defaut": "12",
                 "pictogramme": "a_gym", "couleur": "vert", "formules": [1], "actif": "on"}
        self.assertContains(self.client.post("/administration/activites/nouvelle/", envoi),
                            "Ce lieu n’est pas rattaché au site « Université du Temps de Vivre »")
        self.client.post("/administration/activites/nouvelle/", {**envoi, "lieu_defaut": self.partagee.pk})
        self.assertEqual(Activite.objects.get(nom="Yoga").lieu_defaut, self.partagee)

    def test_seance_lieux_du_site_de_l_activite(self):
        activite = creer_activite("Gym douce", ens=self.mda)
        page = self.client.get(f"/activites/nouvelle-seance/{activite.uuid}/")
        self.assertContains(page, "Salle des Tilleuls")
        self.assertContains(page, "Salle polyvalente")
        self.assertNotContains(page, "Amphithéâtre")
        reponse = self.client.post(f"/activites/nouvelle-seance/{activite.uuid}/", {
            "date": "2026-11-20", "heure_debut": "10:00", "heure_fin": "11:00", "lieu": self.amphi.pk,
            "intervenant": "", "capacite": "10"})
        self.assertEqual(reponse.status_code, 200)  # refusé : lieu d'un autre site
        self.assertFalse(activite.seances.exists())

    def test_lieu_complet_pour_les_participants(self):
        activite = creer_activite("Gym douce", ens=self.mda)
        seance = creer_seance(activite, date=dt.date(2026, 11, 19), lieu=self.salle_mda)
        self.assertEqual(seance.lieu_complet, "Salle des Tilleuls – Maison des Aînés, 12 rue des Tilleuls")
        sans_lieu = creer_seance(creer_activite("Chorale", ens=self.utv), date=dt.date(2026, 11, 19))
        self.assertEqual(sans_lieu.lieu_complet, "Université du Temps de Vivre (salle à confirmer)")
        marie = creer_participant(email="marie@exemple.fr")
        email = emails.mettre_en_file(marie, seance, ModeleEmail.Code.SEANCE_ANNULEE)
        self.assertIn("Salle des Tilleuls – Maison des Aînés, 12 rue des Tilleuls", email.corps + email.sujet
                      + emails.remplacer("{lieu}", emails.valeurs(marie, seance)))

    def test_statistiques_par_site(self):
        creer_activite("Gym douce", ens=self.mda)
        page = self.client.get("/statistiques/")
        self.assertContains(page, "Tous les sites")
        self.assertNotContains(page, "ensemble")


class CorrectionsRelecture(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.mda = Ensemble.objects.get(nom="Maison des Aînés")
        self.utv = Ensemble.objects.get(nom="Université du Temps de Vivre")
        self.utv.adresse = "3 place de la Mairie"
        self.utv.save()

    def test_adresse_de_la_salle_si_hors_du_site_de_l_activite(self):
        amphi = creer_lieu("Amphithéâtre", sites=[self.utv])
        seance = creer_seance(creer_activite("Gym", ens=self.mda), date=dt.date(2026, 11, 19), lieu=amphi)
        self.assertEqual(seance.lieu_complet, "Amphithéâtre – Université du Temps de Vivre, 3 place de la Mairie")

    def test_nom_de_lieu_deja_pris(self):
        creer_lieu("Salle 1", sites=[self.mda])
        reponse = self.client.post("/administration/listes/lieux/nouveau/",
                                   {"nom": "salle 1", "sites": [self.utv.pk], "actif": "on"})
        self.assertContains(reponse, "existe déjà (sites : Maison des Aînés)")

    def test_lieu_par_defaut_inchange_accepte(self):
        salle = creer_lieu("Salle MDA", sites=[self.mda])
        activite = creer_activite("Gym", ens=self.mda, lieu_defaut=salle)
        salle.sites.set([self.utv])
        reponse = self.client.post(f"/administration/activites/{activite.uuid}/", {
            "nom": "Gym douce", "ensemble": self.mda.pk, "lieu_defaut": salle.pk, "capacite_defaut": "12",
            "pictogramme": "a_gym", "couleur": "vert", "formules": [1], "actif": "on"})
        self.assertEqual(reponse.status_code, 302)
        self.assertContains(self.client.get("/administration/listes/formules/nouveau/"), "Ajouter : formule")
