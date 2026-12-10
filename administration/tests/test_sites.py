"""Sites (niveau 1, avec adresse) et lieux (niveau 2, rattachés à un ou plusieurs sites)."""

import datetime as dt

from django.test import Client

from core.models import Activite, Ensemble, Lieu, ModeleEmail
from core.services import emails
from core.services import seances as services_seances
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

    def test_lieu_par_defaut_inchange_accepte(self):
        salle = creer_lieu("Salle MDA", sites=[self.mda])
        activite = creer_activite("Gym", ens=self.mda, lieu_defaut=salle)
        salle.sites.set([self.utv])
        reponse = self.client.post(f"/administration/activites/{activite.uuid}/", {
            "nom": "Gym douce", "ensemble": self.mda.pk, "lieu_defaut": salle.pk, "capacite_defaut": "12",
            "pictogramme": "a_gym", "couleur": "vert", "formules": [1], "actif": "on"})
        self.assertEqual(reponse.status_code, 302)
        self.assertContains(self.client.get("/administration/listes/formules/nouveau/"), "Ajouter : formule")


class LieuxParSite(TestAvecHeure):
    """Le nom d'un lieu est propre à chaque site : deux sites peuvent avoir chacun leur « Salle 1 » (deux lieux
    distincts) ; un lieu partagé reste un seul lieu pour tous ses sites."""

    NOUVEAU = "/administration/listes/lieux/nouveau/"

    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.mda = Ensemble.objects.get(nom="Maison des Aînés")
        self.utv = Ensemble.objects.get(nom="Université du Temps de Vivre")
        self.gymnase = Ensemble.objects.create(nom="Gymnase municipal")
        self.salle_mda = creer_lieu("Salle 1", sites=[self.mda])

    def creer(self, nom, *sites, **extra):
        return self.client.post(self.NOUVEAU, {"nom": nom, "sites": [s.pk for s in sites], "actif": "on", **extra},
                                follow=True)

    def test_meme_nom_dans_un_autre_site(self):
        reponse = self.creer("Salle 1", self.utv)
        self.assertContains(reponse, "Enregistré.")
        self.assertContains(reponse, "Un lieu « Salle 1 » existe aussi pour le site « Maison des Aînés » : ce sont "
                                     "deux lieux distincts")
        salle_utv = Lieu.objects.exclude(pk=self.salle_mda.pk).get(nom="Salle 1")
        self.assertEqual(list(salle_utv.sites.all()), [self.utv])
        self.assertEqual(list(self.salle_mda.sites.all()), [self.mda])

    def test_meme_nom_dans_le_meme_site_refuse(self):
        reponse = self.creer(" salle 1 ", self.mda)
        self.assertContains(reponse, "Le site « Maison des Aînés » a déjà un lieu « Salle 1 » : donnez un autre nom")
        self.assertEqual(Lieu.objects.filter(nom__iexact="salle 1").count(), 1)

    def test_lieu_desactive_du_meme_nom(self):
        self.salle_mda.actif = False
        self.salle_mda.save()
        self.assertContains(self.creer("Salle 1", self.mda), "« Salle 1 » (désactivé) : réactivez-le")

    def test_lieu_partage_compte_pour_chacun_de_ses_sites(self):
        creer_lieu("Parc", sites=[self.mda, self.utv])
        self.assertContains(self.creer("Parc", self.utv), "Le site « Université du Temps de Vivre » a déjà un lieu")
        self.assertContains(self.creer("Parc", self.gymnase), "Enregistré.")
        self.assertEqual(Lieu.objects.filter(nom="Parc").count(), 2)

    def test_cocher_un_site_qui_a_deja_ce_nom_refuse(self):
        salle_utv = creer_lieu("Salle 1", sites=[self.utv])
        reponse = self.client.post(f"/administration/listes/lieux/{salle_utv.uuid}/",
                                   {"nom": "Salle 1", "sites": [self.utv.pk, self.mda.pk], "actif": "on"})
        self.assertContains(reponse, "Le site « Maison des Aînés » a déjà un lieu « Salle 1 »")
        self.assertEqual(list(salle_utv.sites.all()), [self.utv])

    def test_modifier_un_lieu_sans_toucher_au_nom(self):
        creer_lieu("Salle 1", sites=[self.utv])
        reponse = self.client.post(f"/administration/listes/lieux/{self.salle_mda.uuid}/",
                                   {"nom": "Salle 1", "sites": [self.mda.pk]}, follow=True)
        self.assertContains(reponse, "Enregistré.")
        self.assertNotContains(reponse, "existe aussi")
        self.salle_mda.refresh_from_db()
        self.assertFalse(self.salle_mda.actif)

    def test_salle_deja_prise_seulement_pour_le_meme_lieu(self):
        salle_utv = creer_lieu("Salle 1", sites=[self.utv])
        partagee = creer_lieu("Salle polyvalente", sites=[self.mda, self.utv])
        jour = dt.date(2026, 11, 20)
        creer_seance(creer_activite("Gym douce", ens=self.mda), date=jour, lieu=self.salle_mda)
        creer_seance(creer_activite("Chorale", ens=self.mda), date=jour, lieu=partagee)
        heure = (dt.time(10, 0), dt.time(11, 0))
        self.assertEqual(services_seances.salle_occupee(salle_utv, jour, *heure), [])
        self.assertEqual(len(services_seances.salle_occupee(self.salle_mda, jour, *heure)), 1)
        self.assertEqual(len(services_seances.salle_occupee(partagee, jour, *heure)), 1)

    def test_listes_de_choix(self):
        salle_utv = creer_lieu("Salle 1", sites=[self.utv])
        page = self.client.get("/administration/activites/nouvelle/")
        self.assertContains(page, "Salle 1 – Maison des Aînés")
        self.assertContains(page, "Salle 1 – Université du Temps de Vivre")
        seance = self.client.get(f"/activites/nouvelle-seance/{creer_activite('Yoga', ens=self.utv).uuid}/")
        self.assertContains(seance, f'value="{salle_utv.pk}"')
        self.assertNotContains(seance, f'value="{self.salle_mda.pk}"')
        self.assertNotContains(seance, "Salle 1 –")
        self.assertEqual(Lieu.libelles([self.salle_mda]), {self.salle_mda.pk: "Salle 1"})
