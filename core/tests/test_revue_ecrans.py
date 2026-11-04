"""Corrections issues de la revue indépendante : droits, sécurité et écrans."""

import datetime as dt

from django.test import Client

from core.models import Agent, DroitSecteur, Inscription, Parametres
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)

S = Inscription.Statut
MARDI = dt.date(2026, 11, 10)


class IntervenantPointageSeul(TestAvecHeure):
    def test_droit_08_intervenant_sans_ajout_ni_liste_des_fiches(self):
        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        compte = creer_agent("intervenant")
        interv = creer_intervenant(compte=compte)
        seance = creer_seance(creer_activite(), date=MARDI, debut=(9, 30), fin=(10, 30), intervenant=interv)
        inscrire_direct(creer_participant(prenom="Inscrite", nom="Ici"), seance)
        creer_participant(prenom="Etrangere", nom="Ailleurs")
        client = Client()
        connecter(client, compte)
        page = client.get(f"/accueil/pointage/{seance.uuid}/")
        self.assertContains(page, "Inscrite Ici")
        self.assertNotContains(page, "Ajouter une personne")
        self.assertEqual(client.get(f"/accueil/pointage/{seance.uuid}/ajouter/").status_code, 403)
        client.post(f"/accueil/pointage/{seance.uuid}/ajouter/", {"rapide": "1", "nom": "X", "prenom": "Y"})
        self.assertFalse(Inscription.objects.filter(participant__nom="X").exists())


class CoordonneesDansLeFormulaire(TestAvecHeure):
    def test_droit_19_modifier_une_fiche_sans_voir_ni_effacer_les_coordonnees(self):
        agent = creer_agent(acces_coordonnees="aucune")
        p = creer_participant(prenom="Marie", nom="Colin", telephone="06 99", email="marie@exemple.fr")
        p.note = "Note interne"
        p.save()
        client = Client()
        connecter(client, agent)
        page = client.get(f"/participants/fiche/{p.uuid}/modifier/")
        self.assertNotContains(page, "06 99")
        self.assertNotContains(page, "marie@exemple.fr")
        self.assertContains(page, "Coordonnées non visibles avec votre profil")
        f1 = p.adhesions.get().formules.first()
        client.post(f"/participants/fiche/{p.uuid}/modifier/", {"prenom": "Marie", "nom": "Colin-Martin",
                                                                 "formules": [f1.pk]})
        p.refresh_from_db()
        self.assertEqual((p.nom, p.telephone, p.email, p.note), ("Colin-Martin", "06 99", "marie@exemple.fr",
                                                                 "Note interne"))


class AccueilSelonLesDroits(TestAvecHeure):
    def test_droit_20_pas_de_bouton_de_pointage_sans_le_droit(self):
        creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30))
        client = Client()
        connecter(client, creer_agent(peut_pointer=False))
        page = client.get("/accueil/")
        self.assertContains(page, "Gym douce")
        self.assertNotContains(page, "Faire le pointage")
        self.assertContains(page, "Voir la séance")

    def test_bandeau_des_jours_le_week_end(self):
        client = Client()
        connecter(client, creer_agent())
        page = client.get("/accueil/?jour=2026-11-14")
        self.assertContains(page, "daystrip sept")
        self.assertContains(page, "?jour=2026-11-15")


class FicheSelonLesSecteurs(TestAvecHeure):
    def test_droit_21_liens_et_actions_de_la_fiche_selon_les_secteurs(self):
        utv = ensemble("Université du Temps de Vivre")
        num = creer_activite("Atelier numérique", ens=utv)
        agent = creer_agent("gestionnaire")
        DroitSecteur.objects.create(agent=agent, ensemble=utv, niveau="aucun")
        p = creer_participant()
        future = creer_seance(num, date=dt.date(2026, 11, 20))
        inscrire_direct(p, future)
        passee = creer_seance(num, date=dt.date(2026, 11, 3))
        inscrire_direct(p, passee, statut=S.RETIRE, statut_avant_retrait=S.INSCRIT, retrait_tardif=True,
                        retrait_justifie=False)
        client = Client()
        connecter(client, agent)
        page = client.get(f"/participants/fiche/{p.uuid}/")
        self.assertContains(page, "Atelier numérique")
        self.assertNotContains(page, f"/activites/seance/{future.uuid}/")
        self.assertNotContains(page, "Marquer justifié")


class Formulaires(TestAvecHeure):
    def test_rg09_choix_obligatoire_pas_marque_facultatif(self):
        agent = creer_agent()
        p = creer_participant()
        seance = creer_seance(creer_activite(), date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0))
        inscription = inscrire_direct(p, seance)
        client = Client()
        connecter(client, agent)
        page = client.get(f"/activites/inscription/{inscription.uuid}/retirer/")
        contenu = page.content.decode()
        legende = contenu[contenu.index("Ce retrait est"):contenu.index("Ce retrait est") + 80]
        self.assertNotIn("facultatif", legende)

    def test_changement_de_mot_de_passe_compte_les_echecs(self):
        agent = creer_agent()
        client = Client()
        connecter(client, agent)
        for _ in range(5):
            client.post("/mon-compte/mot-de-passe/", {"actuel": "faux", "mot_de_passe": "Nouveau-Secret-42",
                                                       "confirmation": "Nouveau-Secret-42"})
        agent = Agent.objects.get(pk=agent.pk)
        self.assertEqual(agent.echecs_connexion, 5)
        self.assertIsNotNone(agent.verrouille_jusqua)
