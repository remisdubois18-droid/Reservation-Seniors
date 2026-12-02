"""Écarts relevés par l'audit de conformité au cahier des charges (novembre 2026), un test par correction."""

import datetime as dt
import json

from django.test import Client

from core.models import AContacter, EmailEnFile, Inscription, Participant
from core.services import rgpd
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_lieu,
    creer_participant,
    creer_seance,
    formule,
    inscrire_direct,
)
from statistiques.xlsx import nom_de_feuille

S = Inscription.Statut


class Accueil(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent("agent")
        connecter(self.client, self.agent)

    def test_bandeau_avec_le_samedi_quand_il_y_a_une_seance(self):
        self.assertContains(self.client.get("/accueil/"), "daystrip cinq")
        creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 14))  # samedi
        self.assertContains(self.client.get("/accueil/"), "daystrip six")
        creer_seance(creer_activite("Marche santé"), date=dt.date(2026, 11, 15))  # dimanche
        self.assertContains(self.client.get("/accueil/"), "daystrip sept")

    def test_bouton_hors_connexion_seulement_s_il_y_a_un_pointage_possible(self):
        self.assertNotContains(self.client.get("/accueil/"), "Pointage hors connexion")
        creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 10))
        reponse = self.client.get("/accueil/")
        self.assertContains(reponse, "Pointage hors connexion")
        self.assertContains(reponse, "data-hors-ligne-seulement hidden")
        sans_pointage = Client()
        connecter(sans_pointage, creer_agent("agent", peut_pointer=False))
        self.assertNotContains(sans_pointage.get("/accueil/"), "Pointage hors connexion")

    def test_personnes_a_contacter_comptees_une_fois(self):
        marie = creer_participant(prenom="Marie")
        seance1, seance2 = creer_seance(date=dt.date(2026, 11, 12)), creer_seance(date=dt.date(2026, 11, 13))
        for seance in (seance1, seance2):
            AContacter.objects.create(participant=marie, seance=seance, raison=AContacter.Raison.SEANCE_ANNULEE)
        self.assertContains(self.client.get("/accueil/"), "1 personne à contacter")


class Seances(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("agent"))

    def test_on_peut_retirer_l_intervenant(self):
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12),
                              intervenant=creer_intervenant("Anne Vidal"), lieu=creer_lieu("Salle 2"))
        reponse = self.client.get(f"/activites/seance/{seance.uuid}/modifier/")
        self.assertContains(reponse, "Personne")
        self.client.post(f"/activites/seance/{seance.uuid}/modifier/", {
            "heure_debut": "10:00", "heure_fin": "11:00", "lieu": seance.lieu_id or "", "intervenant": "",
            "capacite": seance.capacite, "confirme": "1"})
        seance.refresh_from_db()
        self.assertIsNone(seance.intervenant)


class ExportExcel(TestAvecHeure):
    def test_noms_d_onglets_acceptes_par_excel(self):
        deja = set()
        self.assertEqual(nom_de_feuille("'Club'", deja), "Club")
        self.assertEqual(nom_de_feuille("History", deja), "History (2)")


class Participants(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("agent"))

    def test_formules_obligatoires_sans_mention_facultatif(self):
        page = self.client.get("/participants/nouvelle-fiche/")
        texte = page.content.decode()
        debut = texte.index("Formule(s) de l’adhésion 2026")
        self.assertNotIn("facultatif", texte[debut:debut + 120])
        reponse = self.client.post("/participants/nouvelle-fiche/", {"nom": "Durand", "prenom": "Marc"})
        self.assertContains(reponse, "Cochez au moins une formule.")

    def test_coordonnees_non_saisies_par_un_compte_de_secteur(self):
        client = Client()
        connecter(client, creer_agent("agent", acces_coordonnees="secteurs"))
        page = client.get("/participants/nouvelle-fiche/")
        self.assertNotContains(page, 'name="telephone"')
        self.assertContains(self.client.get("/participants/nouvelle-fiche/"), 'name="telephone"')

    def test_fiche_activites_suivies_et_trois_prochaines_seances(self):
        marie = creer_participant(prenom="Marie")
        gym = creer_activite("Gym douce")
        for jour in (11, 12, 13, 16, 17):
            inscrire_direct(marie, creer_seance(gym, date=dt.date(2026, 11, jour)))
        page = self.client.get(f"/participants/fiche/{marie.uuid}/")
        self.assertContains(page, '<span class="pill pill-plum pill-lg">Gym douce</span>', html=False)
        self.assertContains(page, "Voir les 2 autres séances à venir")


class DonneesPersonnelles(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")

    def test_tache_et_recherche(self):
        self.assertContains(self.client.get("/administration/"), "Répondre à une demande sur les données personnelles")
        page = self.client.get("/administration/donnees-personnelles/")
        self.assertContains(page, f"/administration/donnees-personnelles/{self.marie.uuid}/")

    def test_compte_qui_n_a_que_ce_droit(self):
        client = Client()
        connecter(client, creer_agent("animateur", donnees_personnelles=True))
        self.assertContains(client.get("/administration/"), "Répondre à une demande sur les données personnelles")
        page = client.get(f"/administration/donnees-personnelles/{self.marie.uuid}/")
        self.assertContains(page, "/administration/donnees-personnelles/\"")

    def test_anonymisation_efface_les_motifs_de_retrait(self):
        seance = creer_seance(date=dt.date(2026, 11, 3))
        inscrire_direct(self.marie, seance, statut=S.RETIRE, motif_retrait="hospitalisée")
        rgpd.anonymiser(None, self.marie)
        self.assertFalse(Inscription.objects.filter(participant=self.marie).exclude(motif_retrait="").exists())
        self.assertTrue(Participant.objects.get(pk=self.marie.pk).anonymise_le)

    def test_export_avec_e_mails_et_demandes_de_contact(self):
        seance = creer_seance(date=dt.date(2026, 11, 12))
        EmailEnFile.objects.create(destinataire="marie@exemple.fr", sujet="Séance annulée", corps="Bonjour Marie",
                                   participant=self.marie, prochaine_tentative=self.maintenant)
        AContacter.objects.create(participant=self.marie, seance=seance, raison=AContacter.Raison.SEANCE_ANNULEE)
        donnees = json.loads(rgpd.exporter_json(self.marie))
        self.assertEqual(donnees["emails"][0]["objet"], "Séance annulée")
        self.assertEqual(donnees["a_contacter"][0]["raison"], "Séance annulée")


class PointsOuvertsReglables(TestAvecHeure):
    """PO-10, PO-11 : comportement par défaut inchangé, l'autre choix possible par les paramètres. PO-13 tranché."""

    def test_po10_date_d_ouverture_du_renouvellement(self):
        from core.models import Parametres
        from core.services import participants as services

        self.assertEqual(services.date_ouverture_renouvellement(2026), dt.date(2026, 12, 15))
        self.assertFalse(services.renouvellement_ouvert(dt.date(2026, 12, 14)))
        Parametres.objects.filter(pk=1).update(renouvellement_jour=31, renouvellement_mois=11)
        self.assertEqual(services.date_ouverture_renouvellement(2026), dt.date(2026, 11, 30))
        self.assertTrue(services.renouvellement_ouvert(dt.date(2026, 12, 1)))

    def test_po11_place_en_attente_apres_le_seuil(self):
        from core.models import Parametres
        from core.services import inscriptions as regles
        from core.tests.test_absences_annee import absent_au_pointage

        seance = creer_seance(date=dt.date(2026, 11, 12), capacite=1)
        occupant, attente = creer_participant(), creer_participant(prenom="Jean")
        i_occupant = inscrire_direct(occupant, seance)
        inscrire_direct(attente, seance, statut=S.EN_ATTENTE, position=1)
        for jour in (1, 2, 5):  # trois absences injustifiées en octobre : seuil atteint
            absent_au_pointage(attente, creer_seance(date=dt.date(2026, 10, jour)))
        Parametres.objects.filter(pk=1).update(attente_valable_apres_seuil=False)
        regles.retirer(None, i_occupant, justifie=True)
        self.assertEqual(Inscription.objects.get(participant=attente).statut, S.A_CONFIRMER)

    def test_po13_adhesion_et_formule_toujours_controlees_a_l_ajout_sur_place(self):
        from core.services import pointage

        self.regler_heure(2026, 11, 10, 10, 15)
        activite = creer_activite(formules=[formule("Formule 2")])
        seance = creer_seance(activite, date=dt.date(2026, 11, 10), debut=(10, 0), fin=(11, 0))
        with self.assertRaises(pointage.ErreurPointage) as erreur:
            pointage.ajouter_sur_place(None, seance, creer_participant(annee=2025, formules=("Formule 2",)))
        self.assertEqual(erreur.exception.code, "adhesion")
        with self.assertRaises(pointage.ErreurPointage) as erreur:
            pointage.ajouter_sur_place(None, seance, creer_participant(formules=("Formule 1",)))
        self.assertEqual(erreur.exception.code, "formule")
        self.assertFalse(Inscription.objects.filter(seance=seance).exists())
        pointage.ajouter_sur_place(None, seance, creer_participant(formules=("Formule 2",)))
        self.assertEqual(Inscription.objects.filter(seance=seance).count(), 1)


class PointageSurDeuxAppareils(TestAvecHeure):
    """PO-17 : une validation faite entre-temps sur un autre appareil n'est pas écrasée sans le montrer."""

    def test_ecart_montre_puis_saisie_gardee_sur_demande(self):
        from core.models import LignePointage
        from core.services import pointage

        self.regler_heure(2026, 11, 10, 10, 15)
        seance = creer_seance(date=dt.date(2026, 11, 10), debut=(10, 0), fin=(11, 0))
        marie, jean = creer_participant(prenom="Marie"), creer_participant(prenom="Jean")
        inscrire_direct(marie, seance)
        inscrire_direct(jean, seance)
        client = Client()
        connecter(client, creer_agent("agent"))
        page = client.get(f"/accueil/pointage/{seance.uuid}/")
        self.assertContains(page, 'name="version" value=""')
        pointage.valider(None, seance, {marie.pk: False, jean.pk: True})  # tablette A : Marie absente
        envoi = {"version": "", "confirme": "1", f"etat-{marie.uuid}": "present", f"etat-{jean.uuid}": "present"}
        reponse = client.post(f"/accueil/pointage/{seance.uuid}/", envoi)  # tablette B : tout le monde présent
        self.assertContains(reponse, "Pointage déjà validé sur un autre appareil")
        self.assertContains(reponse, "absent → présent")
        self.assertFalse(LignePointage.objects.get(participant=marie).present)  # rien n'est écrasé
        client.post(f"/accueil/pointage/{seance.uuid}/", {**envoi, "version": "1", "ecart_vu": "1"})
        self.assertTrue(LignePointage.objects.get(participant=marie).present)
