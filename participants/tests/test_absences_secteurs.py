"""Absences répétées et écran d'inscription limités aux secteurs de l'agent (audit du 21 décembre 2026, DRO-05).

La règle de calcul ne change pas (RG-21 : toutes activités confondues ; RG-23 : liste visible des agents qui voient
des séances) : seuls les personnes et les séances montrées sont limitées aux activités que l'agent peut lire, et le
détail d'une personne précise demande l'accès à sa fiche.
"""

import datetime as dt

from django.test import Client

from administration.tests.test_cloisonnement import SITE_A, SITE_B, limite_au_site
from core.models import Inscription
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)
from core.tests.test_absences_annee import absent_au_pointage


class Dro05AbsencesParSecteur(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.gym_a = creer_activite("Gym du site A", ens=ensemble(SITE_A))
        self.chant_b = creer_activite("Chorale du site B", ens=ensemble(SITE_B))
        self.alice = creer_participant(nom="Absente-Ici", prenom="Alice")
        self.bruno = creer_participant(nom="Absent-Ailleurs", prenom="Bruno")
        for jour in (1, 2, 3):
            absent_au_pointage(self.alice, creer_seance(self.gym_a, date=dt.date(2026, 10, jour)))
            absent_au_pointage(self.bruno, creer_seance(self.chant_b, date=dt.date(2026, 10, jour)))
        # Gestionnaire (fiches en modification) limité au site A.
        self.limite = limite_au_site(creer_agent("gestionnaire", nom="Lucie Limitée"), SITE_A)
        self.client = Client()
        connecter(self.client, self.limite)

    def test_dro05_liste_sans_les_personnes_des_autres_sites(self):
        page = self.client.get("/participants/absences-repetees/").content.decode()
        self.assertIn("ABSENTE-ICI", page)
        self.assertNotIn("Absent-Ailleurs", page)

    def test_dro05_inscription_a_confirmer_d_un_autre_site_masquee(self):
        a_confirmer_b = inscrire_direct(self.alice, creer_seance(self.chant_b, date=dt.date(2026, 11, 20)),
                                        statut=Inscription.Statut.A_CONFIRMER)
        page = self.client.get("/participants/absences-repetees/").content.decode()
        self.assertNotIn("inscription à confirmer", page)
        detail = self.client.get(f"/participants/absences-repetees/{self.alice.uuid}/").content.decode()
        self.assertNotIn("Chorale du site B", detail)
        self.assertTrue(Inscription.objects.filter(pk=a_confirmer_b.pk).exists())

    def test_dro05_detail_sans_les_seances_des_autres_sites(self):
        # Bruno n'a d'absences que sur le site B : le détail n'en montre aucune séance.
        detail = self.client.get(f"/participants/absences-repetees/{self.bruno.uuid}/")
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("Chorale du site B", detail.content.decode())
        self.assertIn("3 autres absences comptent", detail.content.decode())

    def test_dro05_le_nombre_reste_celui_de_la_regle(self):
        # Une absence de plus sur le site B : Alice compte 4 absences (RG-21), le détail en montre 3 du site A.
        absent_au_pointage(self.alice, creer_seance(self.chant_b, date=dt.date(2026, 10, 9)))
        page = self.client.get("/participants/absences-repetees/").content.decode()
        self.assertIn("4 absences", page)
        detail = self.client.get(f"/participants/absences-repetees/{self.alice.uuid}/").content.decode()
        self.assertEqual(detail.count("Gym du site A"), 3)
        self.assertIn("Une autre absence compte", detail)

    def test_dro05_detail_refuse_sans_acces_a_la_fiche(self):
        # Profil « Animateur » : séances en lecture, fiches : non. Il n'anime pas l'activité d'Alice.
        animateur = creer_agent("animateur")
        client = Client()
        connecter(client, animateur)
        self.assertEqual(client.get("/participants/absences-repetees/").status_code, 200)
        self.assertEqual(client.get(f"/participants/absences-repetees/{self.alice.uuid}/").status_code, 403)
        self.assertNotIn(f"/participants/absences-repetees/{self.alice.uuid}/",
                         client.get("/participants/absences-repetees/").content.decode())

    def test_dro05_animateur_voit_le_detail_de_ses_inscrits(self):
        animateur = creer_agent("animateur")
        self.gym_a.animateurs.add(animateur)
        inscrire_direct(self.alice, creer_seance(self.gym_a, date=dt.date(2026, 11, 19)))
        client = Client()
        connecter(client, animateur)
        self.assertEqual(client.get(f"/participants/absences-repetees/{self.alice.uuid}/").status_code, 200)


class Dro05EcranInscription(TestAvecHeure):
    def test_dro05_autres_inscriptions_limitees_aux_activites_lisibles(self):
        gym_a = creer_activite("Gym du site A", ens=ensemble(SITE_A))
        chant_b = creer_activite("Chorale du site B", ens=ensemble(SITE_B))
        personne = creer_participant(nom="Durand")
        inscrire_direct(personne, creer_seance(chant_b, date=dt.date(2026, 11, 18)))
        inscrire_direct(personne, creer_seance(gym_a, date=dt.date(2026, 11, 17)))
        seance = creer_seance(gym_a, date=dt.date(2026, 11, 24))
        limite = limite_au_site(creer_agent("gestionnaire"), SITE_A)
        client = Client()
        connecter(client, limite)
        page = client.get(f"/activites/seance/{seance.uuid}/inscrire/{personne.uuid}/").content.decode()
        self.assertIn("Gym du site A", page)
        self.assertNotIn("Chorale du site B", page)

    def test_dro05_conflit_d_horaire_ne_nomme_pas_une_activite_d_un_autre_site(self):
        gym_a = creer_activite("Gym du site A", ens=ensemble(SITE_A))
        chant_b = creer_activite("Chorale du site B", ens=ensemble(SITE_B))
        personne = creer_participant(nom="Durand")
        inscrire_direct(personne, creer_seance(chant_b, date=dt.date(2026, 11, 24)))
        seance = creer_seance(gym_a, date=dt.date(2026, 11, 24))
        adresse = f"/activites/seance/{seance.uuid}/inscrire/{personne.uuid}/"
        limite = limite_au_site(creer_agent("gestionnaire"), SITE_A)
        client = Client()
        connecter(client, limite)
        page = client.get(adresse).content.decode()
        self.assertIn("déjà inscrite à une autre activité sur le même créneau", page)
        self.assertNotIn("Chorale du site B", page)
        # Récapitulatif « chaque semaine » : même message.
        recap = client.post(adresse, {"chaque_semaine": "on", "jusqu_au": "2026-12-01"}).content.decode()
        self.assertNotIn("Chorale du site B", recap)
        # Qui voit les deux sites lit toujours le nom de l'activité.
        tout = Client()
        connecter(tout, creer_agent("gestionnaire"))
        self.assertIn("Chorale du site B", tout.get(adresse).content.decode())
