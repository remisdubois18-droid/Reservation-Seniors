"""Modifier, archiver ou supprimer une activité, y compris depuis l'espace Activités."""

import datetime as dt

from django.test import Client

from core.models import Activite, Evenement, Seance
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

PASSE = dt.date(2026, 11, 3)
A_VENIR = dt.date(2026, 11, 17)


class SupprimerOuArchiver(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.activite = creer_activite("Yoga")

    def url(self):
        return f"/administration/activites/{self.activite.uuid}/supprimer/"

    def test_activite_sans_inscription_supprimee_avec_ses_seances(self):
        creer_seance(self.activite, date=A_VENIR)
        page = self.client.get(f"/administration/activites/{self.activite.uuid}/")
        self.assertContains(page, "Supprimer l’activité")
        self.client.post(self.url(), {"action": "supprimer"})
        self.assertFalse(Activite.objects.filter(nom="Yoga").exists())
        self.assertFalse(Seance.objects.exists())
        self.assertTrue(Evenement.objects.filter(action="activite_supprimee").exists())

    def test_activite_avec_inscriptions_jamais_supprimee(self):
        inscrire_direct(creer_participant(), creer_seance(self.activite, date=PASSE))
        page = self.client.get(f"/administration/activites/{self.activite.uuid}/")
        self.assertNotContains(page, "Supprimer l’activité")
        self.assertContains(page, "Archivez-la")
        self.client.post(self.url(), {"action": "supprimer"})  # même en forçant
        self.assertTrue(Activite.objects.filter(pk=self.activite.pk).exists())

    def test_archiver_garde_l_historique(self):
        inscrire_direct(creer_participant(), creer_seance(self.activite, date=PASSE))
        self.client.post(self.url(), {"action": "archiver"})
        self.activite.refresh_from_db()
        self.assertFalse(self.activite.actif)
        self.assertEqual(self.activite.seances.count(), 1)
        self.assertTrue(Evenement.objects.filter(action="activite_archivee").exists())

    def test_archivage_refuse_tant_qu_il_reste_des_seances_a_venir(self):
        inscrire_direct(creer_participant(), creer_seance(self.activite, date=PASSE))
        a_venir = creer_seance(self.activite, date=A_VENIR)
        inscrire_direct(creer_participant(), a_venir)
        self.assertContains(self.client.get(f"/administration/activites/{self.activite.uuid}/"),
                            "1 séance à venir")
        self.client.post(self.url(), {"action": "archiver"})
        self.activite.refresh_from_db()
        self.assertTrue(self.activite.actif)
        # Décocher « active » dans le formulaire est refusé de la même façon.
        reponse = self.client.post(f"/administration/activites/{self.activite.uuid}/", {
            "nom": "Yoga", "ensemble": self.activite.ensemble.pk, "capacite_defaut": 15, "pictogramme": "a_gym",
            "couleur": "vert", "formules": list(self.activite.formules.values_list("pk", flat=True)),
        })
        self.assertContains(reponse, "annulez-les d’abord")
        self.activite.refresh_from_db()
        self.assertTrue(self.activite.actif)
        a_venir.statut = Seance.Statut.ANNULEE
        a_venir.save()
        self.client.post(self.url(), {"action": "archiver"})
        self.activite.refresh_from_db()
        self.assertFalse(self.activite.actif)

    def test_reserve_a_qui_gere_les_activites(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertEqual(client.post(self.url(), {"action": "supprimer"}).status_code, 403)
        self.assertTrue(Activite.objects.filter(pk=self.activite.pk).exists())


class DepuisLEspaceActivites(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.activite = creer_activite("Yoga")
        self.seance = creer_seance(self.activite, date=A_VENIR)

    def test_boutons_et_retour(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        semaine = client.get("/activites/?semaine=2026-11-16")
        self.assertContains(semaine, "Modifier ou supprimer une activité")
        page = client.get(f"/activites/seance/{self.seance.uuid}/")
        self.assertContains(page, "Modifier l’activité « Yoga »")
        retour = f"/activites/seance/{self.seance.uuid}/"
        formulaire = client.get(f"/administration/activites/{self.activite.uuid}/?retour={retour}")
        self.assertContains(formulaire, f'name="retour" value="{retour}"')
        reponse = client.post(f"/administration/activites/{self.activite.uuid}/", {
            "nom": "Yoga doux", "ensemble": self.activite.ensemble.pk, "capacite_defaut": 15, "pictogramme": "a_gym",
            "couleur": "vert", "formules": list(self.activite.formules.values_list("pk", flat=True)), "actif": "on",
            "retour": retour,
        })
        self.assertRedirects(reponse, retour, fetch_redirect_response=False)

    def test_retour_vers_un_autre_site_ignore(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(f"/administration/activites/{self.activite.uuid}/?retour=https://exemple.com/")
        self.assertNotContains(page, "exemple.com")

    def test_animateur_ne_voit_pas_les_boutons(self):
        client = Client()
        animateur = creer_agent("animateur")
        self.activite.animateurs.add(animateur)
        connecter(client, animateur)
        self.assertNotContains(client.get("/activites/?semaine=2026-11-16"), "Modifier ou supprimer une activité")
