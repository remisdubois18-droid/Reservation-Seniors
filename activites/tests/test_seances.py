"""Lot 2 — calendrier de la semaine (7.3), gestion d'une séance (7.4), séances simples et répétées."""

import datetime as dt

from django.test import Client

from core.models import AContacter, EmailEnFile, Evenement, Formule, Inscription, Seance
from core.services import absences
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_lieu,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)

S = Inscription.Statut


class Calendrier(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.gym = creer_activite("Gym douce", couleur="vert", capacite=2)

    def test_semaine_courante_par_defaut_avec_places(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=3)
        inscrire_direct(creer_participant(), seance)
        reponse = self.client.get("/activites/")
        self.assertContains(reponse, "Gym douce")
        self.assertContains(reponse, "2 places")
        self.assertContains(reponse, "c-vert")
        self.assertContains(reponse, f"/activites/seance/{seance.uuid}/")

    def test_complet_et_liste_d_attente(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        inscrire_direct(creer_participant(), seance)
        inscrire_direct(creer_participant(), seance, statut=S.EN_ATTENTE, position=1)
        self.assertContains(self.client.get("/activites/"), "Complet · 1 en attente")

    def test_jour_ferie_signale(self):
        self.assertContains(self.client.get("/activites/?semaine=2026-11-09"), "Armistice 1918")

    def test_samedi_affiche_seulement_s_il_y_a_une_seance(self):
        self.assertNotContains(self.client.get("/activites/"), "Samedi")
        creer_seance(self.gym, date=dt.date(2026, 11, 14))
        self.assertContains(self.client.get("/activites/"), "Samedi 14")

    def test_semaine_precedente_et_suivante(self):
        reponse = self.client.get("/activites/?semaine=2026-11-12")
        self.assertContains(reponse, "?semaine=2026-11-02")
        self.assertContains(reponse, "?semaine=2026-11-16")
        self.assertContains(self.client.get("/activites/?semaine=n-importe-quoi"), "Les activités de la semaine")

    def test_seances_hors_secteur_invisibles(self):
        num = creer_activite("Atelier numérique", ens=ensemble("Université du Temps de Vivre"))
        creer_seance(num, date=dt.date(2026, 11, 12))
        lecteur = creer_agent(niveau_general="aucun")
        from core.models import DroitSecteur

        DroitSecteur.objects.create(agent=lecteur, activite=self.gym, niveau="lecture")
        creer_seance(self.gym, date=dt.date(2026, 11, 12))
        client = Client()
        connecter(client, lecteur)
        reponse = client.get("/activites/")
        self.assertContains(reponse, "Gym douce")
        self.assertNotContains(reponse, "Atelier numérique")
        self.assertNotContains(reponse, "Créer une séance")



class GestionSeance(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.gym = creer_activite("Gym douce", capacite=15)
        self.seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=15)

    def test_trois_onglets_avec_compteurs(self):
        inscrire_direct(creer_participant(prenom="Bernard", nom="Dupont"), self.seance)
        inscrire_direct(creer_participant(prenom="Marie", nom="Colin"), self.seance, statut=S.EN_ATTENTE, position=1)
        url = f"/activites/seance/{self.seance.uuid}/"
        reponse = self.client.get(url)
        self.assertContains(reponse, "Bernard Dupont")
        self.assertContains(reponse, "1 / 15")
        self.assertContains(reponse, "14 places disponibles")
        self.assertContains(reponse, "Inscrire une personne")
        self.assertContains(self.client.get(url + "?onglet=attente"), "Marie Colin")
        self.assertContains(self.client.get(url + "?onglet=seance"), "Annuler la séance")

    def test_animateur_lecture_seule(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        reponse = client.get(f"/activites/seance/{self.seance.uuid}/?onglet=seance")
        self.assertEqual(reponse.status_code, 200)
        self.assertNotContains(reponse, "Annuler la séance")
        self.assertNotContains(reponse, "Inscrire une personne")
        self.assertEqual(client.get(f"/activites/seance/{self.seance.uuid}/modifier/").status_code, 403)
        self.assertEqual(client.get(f"/activites/seance/{self.seance.uuid}/annuler/").status_code, 403)
        self.assertEqual(client.get(f"/activites/seance/{self.seance.uuid}/inscrire/").status_code, 403)


class CreationSeances(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.lieu = creer_lieu("Salle des Tilleuls")
        self.interv = creer_intervenant("Sophie Lambert")
        self.gym = creer_activite("Gym douce", capacite=20, lieu_defaut=self.lieu, intervenant_defaut=self.interv)

    def test_creer_une_seance_avec_les_valeurs_par_defaut(self):
        page = self.client.get(f"/activites/nouvelle-seance/{self.gym.uuid}/")
        self.assertContains(page, 'value="20"')
        reponse = self.client.post(f"/activites/nouvelle-seance/{self.gym.uuid}/", {
            "date": "2026-11-19", "heure_debut": "09:30", "heure_fin": "10:30", "lieu": self.lieu.pk,
            "intervenant": self.interv.pk, "capacite": "20",
        })
        seance = Seance.objects.get()
        self.assertRedirects(reponse, f"/activites/seance/{seance.uuid}/", fetch_redirect_response=False)
        self.assertEqual(seance.capacite, 20)
        self.assertTrue(Evenement.objects.filter(action="seance_creee", seance=seance).exists())

    def test_fin_avant_debut_refusee(self):
        reponse = self.client.post(f"/activites/nouvelle-seance/{self.gym.uuid}/", {
            "date": "2026-11-19", "heure_debut": "10:30", "heure_fin": "09:30", "lieu": self.lieu.pk,
            "capacite": "20",
        })
        self.assertContains(reponse, "L’heure de fin doit être après")
        self.assertFalse(Seance.objects.exists())

    def test_seances_repetees_recapitulatif_puis_creation_sans_jours_feries(self):
        donnees = {
            "premier_jour": "2026-11-04", "dernier_jour": "2026-11-25", "heure_debut": "16:00", "heure_fin": "17:30",
            "lieu": self.lieu.pk, "intervenant": "", "capacite": "80", "sauter_feries": "on",
        }
        url = f"/activites/seances-repetees/{self.gym.uuid}/"
        recap = self.client.post(url, donnees)
        self.assertContains(recap, "3 séances")  # 4, 18, 25 novembre ; le 11 est férié
        self.assertContains(recap, "Armistice 1918")
        self.assertFalse(Seance.objects.exists())
        self.client.post(url, {**donnees, "confirme": "1"})
        self.assertEqual(
            list(Seance.objects.values_list("date", flat=True)),
            [dt.date(2026, 11, 4), dt.date(2026, 11, 18), dt.date(2026, 11, 25)],
        )

    def test_seances_repetees_avec_jours_feries_si_demande(self):
        url = f"/activites/seances-repetees/{self.gym.uuid}/"
        self.client.post(url, {
            "premier_jour": "2026-11-04", "dernier_jour": "2026-11-25", "heure_debut": "16:00",
            "heure_fin": "17:30", "lieu": self.lieu.pk, "capacite": "80", "confirme": "1",
        })
        self.assertEqual(Seance.objects.count(), 4)

    def test_sans_droit_de_modification_pas_de_creation(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertEqual(client.get("/activites/nouvelle-seance/").status_code, 403)
        self.assertEqual(client.get(f"/activites/nouvelle-seance/{self.gym.uuid}/").status_code, 403)


class ModificationAnnulation(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.lieu = creer_lieu("Salle 2")
        self.autre_lieu = creer_lieu("Salle 3")
        self.memo = creer_activite("Atelier mémoire", capacite=2)
        self.seance = creer_seance(self.memo, date=dt.date(2026, 11, 12), capacite=2, lieu=self.lieu)
        self.avec_email = creer_participant(email="bernard@exemple.fr")
        self.sans_email = creer_participant()
        inscrire_direct(self.avec_email, self.seance)
        inscrire_direct(self.sans_email, self.seance)

    def _donnees(self, **extra):
        donnees = {"heure_debut": "10:00", "heure_fin": "11:00", "lieu": self.lieu.pk, "intervenant": "",
                   "capacite": "2"}
        donnees.update(extra)
        return donnees

    def test_capacite_jamais_en_dessous_des_inscrits(self):
        reponse = self.client.post(f"/activites/seance/{self.seance.uuid}/modifier/", self._donnees(capacite="1"))
        self.assertContains(reponse, "Il y a déjà 2 personnes inscrites")
        self.seance.refresh_from_db()
        self.assertEqual(self.seance.capacite, 2)

    def test_modification_confirmee_previent_les_inscrits(self):
        url = f"/activites/seance/{self.seance.uuid}/modifier/"
        recap = self.client.post(url, self._donnees(lieu=self.autre_lieu.pk))
        self.assertContains(recap, "Lieu : Salle 2 → Salle 3")
        self.assertContains(recap, "Les 2 inscrits seront prévenus")
        self.client.post(url, self._donnees(lieu=self.autre_lieu.pk, confirme="1"))
        self.seance.refresh_from_db()
        self.assertEqual(self.seance.lieu, self.autre_lieu)
        email = EmailEnFile.objects.get()
        self.assertEqual(email.destinataire, "bernard@exemple.fr")
        self.assertIn("Salle 3", email.corps)
        self.assertTrue(AContacter.objects.filter(participant=self.sans_email, raison="seance_modifiee").exists())

    def test_seule_la_capacite_ne_previent_personne_et_fait_avancer_la_liste(self):
        attente = creer_participant(email="x@exemple.fr")
        inscrire_direct(attente, self.seance, statut=S.EN_ATTENTE, position=1)
        self.client.post(f"/activites/seance/{self.seance.uuid}/modifier/", self._donnees(capacite="3", confirme="1"))
        inscription = Inscription.objects.get(participant=attente)
        self.assertEqual(inscription.statut, S.INSCRIT)
        self.assertTrue(inscription.depuis_liste_attente)
        self.assertEqual(EmailEnFile.objects.get().code, "inscrit_depuis_attente")

    def test_annulation_retire_tout_sans_absence_et_previent(self):
        attente = creer_participant(email="y@exemple.fr")
        inscrire_direct(attente, self.seance, statut=S.EN_ATTENTE, position=1)
        reponse = self.client.post(f"/activites/seance/{self.seance.uuid}/annuler/", {"motif": "Salle indisponible"})
        self.assertEqual(reponse.status_code, 302)
        self.seance.refresh_from_db()
        self.assertTrue(self.seance.annulee)
        self.assertFalse(self.seance.inscriptions.exclude(statut=S.RETIRE).exists())
        email = EmailEnFile.objects.get()
        self.assertIn("Salle indisponible", email.corps)
        self.assertTrue(AContacter.objects.filter(participant=self.sans_email, raison="seance_annulee").exists())
        self.assertEqual(absences.nombre_absences(self.avec_email), 0)
        # Une séance annulée n'est plus modifiable.
        self.assertEqual(self.client.get(f"/activites/seance/{self.seance.uuid}/modifier/").status_code, 302)


class RechercheSelonLaFormule(TestAvecHeure):
    def test_rg02_seules_les_personnes_avec_une_formule_de_l_activite(self):
        from core.models import Adhesion

        activite = creer_activite("Yoga", formules=Formule.objects.filter(nom="Formule 1"))
        seance = creer_seance(activite, date=dt.date(2026, 11, 19))
        bonne = creer_participant(nom="Avecformule", formules=("Formule 1",))
        autre = creer_participant(nom="Sansformule", formules=("Formule 2",))
        ancienne = creer_participant(nom="Adhesion2025", annee=2025)
        desactivee = creer_participant(nom="Desactivee", formules=("Formule 1",))
        Adhesion.objects.filter(participant=desactivee).update(statut=Adhesion.Statut.DESACTIVEE)
        client = Client()
        connecter(client, creer_agent("agent"))
        page = client.get(f"/activites/seance/{seance.uuid}/inscrire/")
        self.assertContains(page, bonne.nom.upper())
        for absent in (autre, ancienne, desactivee):
            self.assertNotContains(page, absent.nom.upper())
        self.assertContains(page, "(Formule 1) sont proposées")


class AjoutApresLeDebut(TestAvecHeure):
    def test_rg14_ajouter_une_personne_seance_commencee(self):
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 10), debut=(9, 30), fin=(10, 30))
        client = Client()
        connecter(client, creer_agent("agent"))
        page = client.get(f"/activites/seance/{seance.uuid}/")
        self.assertNotContains(page, "Inscrire une personne")
        self.assertContains(page, f"/accueil/pointage/{seance.uuid}/ajouter/")
        retard = creer_participant(prenom="Retard")
        client.post(f"/accueil/pointage/{seance.uuid}/ajouter/", {"participant": str(retard.uuid)})
        self.assertTrue(Inscription.objects.filter(seance=seance, participant=retard, statut="inscrit").exists())
        animateur = Client()
        connecter(animateur, creer_agent("animateur"))
        self.assertNotContains(animateur.get(f"/activites/seance/{seance.uuid}/"), "/ajouter/")
