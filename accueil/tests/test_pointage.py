"""Lot 4 — Accueil « Activités du jour » (7.1) et pointage (7.2) : RG-12 à RG-16."""

import datetime as dt

from django.test import Client

from core.models import (
    AContacter,
    CorrectionPointage,
    Evenement,
    FeuillePointage,
    Inscription,
    LignePointage,
    Parametres,
    Participant,
)
from core.services import absences
from core.services import pointage as services
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

S = Inscription.Statut
MARDI = dt.date(2026, 11, 10)  # aujourd'hui (heure figée 9 h 40)


class Accueil(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.gym = creer_activite("Gym douce")
        self.passee = creer_seance(self.gym, date=MARDI, debut=(8, 0), fin=(9, 0))
        self.en_cours = creer_seance(self.gym, date=MARDI, debut=(9, 30), fin=(10, 30))
        self.plus_tard = creer_seance(creer_activite("Atelier numérique"), date=MARDI, debut=(14, 0), fin=(15, 30))

    def test_activites_du_jour_et_etats(self):
        inscrire_direct(creer_participant(), self.en_cours)
        reponse = self.client.get("/accueil/")
        self.assertContains(reponse, "Pointage à faire")
        self.assertContains(reponse, "En cours")
        self.assertContains(reponse, "Pointage à 14h00")
        self.assertContains(reponse, "1 inscrit")
        self.assertContains(reponse, "Aujourd’hui")

    def test_pointage_fait_affiche_les_presents(self):
        p = creer_participant()
        inscrire_direct(p, self.passee)
        services.valider(self.agent, self.passee, {})
        self.assertContains(self.client.get("/accueil/"), "Pointage fait · 1 présent")

    def test_bandeau_des_jours_pour_regarder_avant_et_apres(self):
        creer_seance(self.gym, date=dt.date(2026, 11, 12))
        reponse = self.client.get("/accueil/?jour=2026-11-12")
        self.assertContains(reponse, "Pointage le jour même")
        self.assertContains(reponse, "?jour=2026-11-02")  # semaine précédente

    def test_bandeau_a_contacter(self):
        AContacter.objects.create(participant=creer_participant(), raison="seance_annulee")
        self.assertContains(self.client.get("/accueil/"), "1 personne à contacter")



class Pointage(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30), capacite=4)
        self.marie = creer_participant(prenom="Marie", nom="Colin")
        self.bernard = creer_participant(prenom="Bernard", nom="Dupont")
        inscrire_direct(self.marie, self.seance)
        inscrire_direct(self.bernard, self.seance)
        self.url = f"/accueil/pointage/{self.seance.uuid}/"

    def test_rg13_tout_le_monde_present_par_defaut_ordre_d_inscription(self):
        reponse = self.client.get(self.url)
        contenu = reponse.content.decode()
        self.assertLess(contenu.index("Marie Colin"), contenu.index("Bernard Dupont"))
        self.assertEqual(contenu.count('value="present" checked'), 2)
        self.assertContains(reponse, "Valider le pointage")

    def test_rg12_validation_avec_confirmation_recapitulant_les_absents(self):
        donnees = {f"etat-{self.marie.uuid}": "present", f"etat-{self.bernard.uuid}": "absent"}
        confirmation = self.client.post(self.url, donnees)
        self.assertContains(confirmation, "Valider le pointage ?")
        self.assertContains(confirmation, "Bernard Dupont")
        self.assertFalse(FeuillePointage.objects.exists())
        self.client.post(self.url, {**donnees, "confirme": "1"})
        feuille = FeuillePointage.objects.get()
        self.assertEqual(
            dict(feuille.lignes.values_list("participant__prenom", "present")), {"Marie": True, "Bernard": False}
        )
        self.assertEqual(absences.nombre_absences(self.bernard), 1)
        self.assertTrue(Evenement.objects.filter(action="pointage_valide").exists())
        self.assertContains(self.client.get(self.url), "Pointage enregistré")

    def test_personnes_retirees_absentes_de_la_liste(self):
        retire = creer_participant(prenom="Paul", nom="Retiré")
        inscrire_direct(retire, self.seance, statut=S.RETIRE, retrait_tardif=True, retrait_justifie=True)
        attente = creer_participant(prenom="Lucie", nom="Attente")
        inscrire_direct(attente, self.seance, statut=S.EN_ATTENTE, position=1)
        reponse = self.client.get(self.url)
        self.assertNotContains(reponse, "Retiré")
        self.assertNotContains(reponse, "Lucie")

    def test_seance_future_ferme_et_bouton_grise(self):
        future = creer_seance(creer_activite(), date=MARDI, debut=(14, 0), fin=(15, 0))
        reponse = self.client.get(f"/accueil/pointage/{future.uuid}/")
        self.assertContains(reponse, "Pointage le jour même")
        self.assertNotContains(reponse, "Valider le pointage")
        with self.assertRaises(services.ErreurPointage):
            services.valider(self.agent, future, {})

    def test_seance_passee_toujours_pointable(self):
        ancienne = creer_seance(creer_activite(), date=dt.date(2026, 11, 3))
        self.assertContains(self.client.get(f"/accueil/pointage/{ancienne.uuid}/"), "Valider le pointage")

    def test_rg16_correction_sans_limite_et_tracee(self):
        services.valider(self.agent, self.seance, {self.bernard.pk: False})
        self.regler_heure(2027, 3, 1)
        connecter(self.client, self.agent)
        page = self.client.get(self.url + "?corriger=1")
        self.assertContains(page, "Enregistrer la correction")
        self.client.post(self.url, {f"etat-{self.marie.uuid}": "present", f"etat-{self.bernard.uuid}": "present",
                                    "confirme": "1"})
        correction = CorrectionPointage.objects.get()
        self.assertEqual((correction.participant, correction.avant, correction.apres), (self.bernard, False, True))
        self.assertEqual(correction.par, self.agent)
        self.assertEqual(FeuillePointage.objects.get().version, 2)
        self.assertTrue(Evenement.objects.filter(action="pointage_corrige", participant=self.bernard).exists())

    def test_double_validation_refusee(self):
        services.valider(self.agent, self.seance, {})
        with self.assertRaises(services.ErreurPointage):
            services.valider(self.agent, self.seance, {})

    def test_rg14_ajout_sur_place_fiche_existante_et_place_restante(self):
        p = creer_participant(prenom="Yvette", nom="Roux")
        page = self.client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/")
        self.assertContains(page, "Roux Yvette")
        self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/", {"participant": p.uuid})
        inscription = Inscription.objects.get(participant=p)
        self.assertTrue(inscription.ajoute_sur_place)
        self.assertEqual(inscription.statut, S.INSCRIT)
        self.assertContains(self.client.get(self.url), "Ajouté(e) sur place")

    def test_rg14_capacite_depassee_seulement_avec_accord(self):
        for _ in range(2):
            inscrire_direct(creer_participant(), self.seance)
        p = creer_participant()
        with self.assertRaises(services.ErreurPointage) as ctx:
            services.ajouter_sur_place(self.agent, self.seance, p)
        self.assertEqual(ctx.exception.code, "complet")
        self.assertContains(self.client.get(self.url), "Ajouter une personne (complet)")

    def test_rg14_ajout_apres_validation_devient_une_correction(self):
        services.valider(self.agent, self.seance, {})
        p = creer_participant()
        services.ajouter_sur_place(self.agent, self.seance, p)
        self.assertTrue(LignePointage.objects.filter(participant=p, present=True, ajoute_sur_place=True).exists())
        self.assertTrue(CorrectionPointage.objects.filter(participant=p, avant=None, apres=True).exists())

    def test_rg15_creation_rapide_desactivee_par_defaut(self):
        page = self.client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/")
        self.assertNotContains(page, "création rapide")
        self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                         {"rapide": "1", "nom": "Nouveau", "prenom": "Jean"})
        self.assertFalse(Participant.objects.filter(nom="Nouveau").exists())

    def test_rg15_creation_rapide_activable(self):
        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        self.assertContains(self.client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/"), "création rapide")
        f1 = self.seance.activite.formules.get(nom="Formule 1")
        self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                         {"rapide": "1", "nom": "Nouveau", "prenom": "Jean", "formule": f1.pk})
        p = Participant.objects.get(nom="Nouveau")
        self.assertTrue(Inscription.objects.filter(participant=p, ajoute_sur_place=True).exists())
        self.assertEqual(list(p.adhesions.get(annee=self.seance.date.year).formules.all()), [f1])
        self.assertTrue(Evenement.objects.filter(action="fiche_creee_rapide").exists())

    def test_rg15_creation_rapide_sans_formule_de_l_activite_refusee(self):
        from core.models import Formule

        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        self.seance.activite.formules.set(Formule.objects.filter(nom="Formule 2"))
        autre = Formule.objects.get(nom="Formule 1")
        for donnees in ({}, {"formule": autre.pk}, {"formule": "x"}):
            self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                             {"rapide": "1", "nom": "Nouveau", "prenom": "Jean", **donnees})
        self.assertFalse(Participant.objects.filter(nom="Nouveau").exists())

    def test_ouverture_simultanee_simple_avertissement(self):
        autre_client = Client()
        autre = creer_agent(nom="Claire Fabre")
        connecter(autre_client, autre)
        autre_client.get(self.url)
        reponse = self.client.get(self.url)
        self.assertContains(reponse, "aussi ouvert sur un autre appareil (par Claire Fabre")
        self.assertContains(reponse, "Valider le pointage")  # pas de blocage

    def test_animateur_peut_pointer_sans_le_reglage_non(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertEqual(client.get(self.url).status_code, 200)
        client2 = Client()
        connecter(client2, creer_agent(peut_pointer=False))
        self.assertEqual(client2.get(self.url).status_code, 403)

    def test_seance_annulee(self):
        self.seance.statut = "annulee"
        self.seance.save()
        self.assertContains(self.client.get(self.url), "Séance annulée")


class AjoutSurPlaceDepassementEtAnimateur(TestAvecHeure):
    """RG-14 : dépassement des places tracé ; animateur seulement sur ses activités ; intervenant extérieur jamais."""

    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce")
        self.seance = creer_seance(self.gym, date=MARDI, debut=(9, 30), fin=(10, 30), capacite=1)
        inscrire_direct(creer_participant(prenom="Deja"), self.seance)
        self.retard = creer_participant(prenom="Retard", nom="Martin")

    def test_seulement_les_personnes_ayant_une_formule_de_l_activite(self):
        from core.models import Formule

        self.gym.formules.set(Formule.objects.filter(nom="Formule 2"))
        bonne = creer_participant(prenom="Bonne", formules=("Formule 2",))
        mauvaise = creer_participant(prenom="Mauvaise", formules=("Formule 1",))
        ancienne = creer_participant(prenom="Ancienne", annee=2025, formules=("Formule 2",))
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/")
        self.assertContains(page, "Bonne")
        self.assertNotContains(page, "Mauvaise")
        self.assertNotContains(page, "Ancienne")
        self.assertContains(page, "avec la formule <b>Formule 2</b> sont proposées")
        for personne in (mauvaise, ancienne):  # même en forçant l'envoi : refusé
            client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                        {"participant": str(personne.uuid), "depasser": "1"})
            self.assertFalse(Inscription.objects.filter(participant=personne).exists())
        client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/", {"participant": str(bonne.uuid), "depasser": "1"})
        self.assertTrue(Inscription.objects.filter(participant=bonne).exists())

    def test_rg14_depassement_autorise_et_trace(self):
        from core.models import Evenement

        agent = creer_agent("agent", nom="Claire Fabre")
        client = Client()
        connecter(client, agent)
        page = client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/")
        self.assertContains(page, "La séance est complète.")
        self.assertContains(page, "Oui, autoriser le dépassement")
        client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/", {"participant": str(self.retard.uuid)})
        self.assertFalse(Inscription.objects.filter(participant=self.retard).exists())  # sans accord : refusé
        client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                    {"participant": str(self.retard.uuid), "depasser": "1"})
        inscription = Inscription.objects.get(participant=self.retard)
        self.assertEqual(inscription.depassement_autorise_par, agent)
        evenement = Evenement.objects.get(action="depassement_places")
        self.assertEqual(evenement.agent_libelle, "Claire Fabre")
        self.assertIn("2 personnes pour 1 places", evenement.resume)
        self.assertContains(client.get(f"/activites/seance/{self.seance.uuid}/"),
                            "dépassement des places autorisé par Claire Fabre")

    def test_animateur_seulement_sur_ses_activites(self):
        animateur = creer_agent("animateur")
        autre = creer_seance(creer_activite("Yoga"), date=MARDI, debut=(9, 0), fin=(10, 0))
        client = Client()
        connecter(client, animateur)
        self.assertEqual(client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/").status_code, 403)
        self.gym.animateurs.add(animateur)
        self.assertEqual(client.get(f"/accueil/pointage/{self.seance.uuid}/ajouter/").status_code, 200)
        self.assertEqual(client.get(f"/accueil/pointage/{autre.uuid}/ajouter/").status_code, 403)
        self.assertContains(client.get(f"/accueil/pointage/{self.seance.uuid}/"), "Ajouter une personne")
        self.assertNotContains(client.get(f"/accueil/pointage/{autre.uuid}/"), "Ajouter une personne")
