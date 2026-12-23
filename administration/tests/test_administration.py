"""Lot 7 — Administration « Je veux… » (7.7), comptes et droits par secteur (section 9), paramètres, journal."""

from django.core import mail
from django.test import Client

from core.models import Agent, DroitSecteur, Evenement, ModeleDroits, ModeleEmail, Parametres
from core.permissions import Droits
from core.services import comptes, emails
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    ensemble,
)


class JeVeux(TestAvecHeure):
    def test_taches_en_langage_courant_selon_les_droits(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        reponse = client.get("/administration/")
        for tache in ("Ajouter un collègue", "Changer les droits d’une personne",
                      "Créer ou modifier une activité",
                      "Gérer les formules", "Gérer les sites et les lieux", "Intervenants et liens de pointage",
                      "Voir les personnes à contacter", "Préparer le renouvellement de fin d’année",
                      "Régler les paramètres", "Voir qui a modifié quoi (journal)"):
            self.assertContains(reponse, tache)

    def test_on_ne_montre_que_ce_qui_est_autorise(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))
        reponse = client.get("/administration/")
        self.assertNotContains(reponse, "Ajouter un collègue")
        self.assertNotContains(reponse, "Régler les paramètres")
        self.assertContains(reponse, "Préparer le renouvellement")
        for adresse in ("/administration/collegues/", "/administration/parametres/", "/administration/journal/",
                        "/administration/e-mails/"):
            self.assertEqual(client.get(adresse).status_code, 403, adresse)

    def test_taches_rangees_par_theme(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        contenu = client.get("/administration/").content.decode()
        themes = ["Équipe et accès", "Activités et lieux", "Participants", "E-mails et réglages", "Suivi"]
        positions = [contenu.index(f">{theme}</h2>") for theme in themes]
        self.assertEqual(positions, sorted(positions))
        # Chaque tâche sous son thème : comptes avant activités, activités avant fiches, réglages avant journal.
        self.assertLess(contenu.index("Ajouter un collègue"), positions[1])
        self.assertTrue(positions[1] < contenu.index("Gérer les formules") < positions[2])
        self.assertTrue(positions[2] < contenu.index("Rechercher ou créer une fiche") < positions[3])
        self.assertTrue(positions[3] < contenu.index("Régler les paramètres") < positions[4])
        self.assertLess(positions[4], contenu.index("Voir qui a modifié quoi"))

    def test_theme_vide_masque(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))
        reponse = client.get("/administration/")
        self.assertNotContains(reponse, "Équipe et accès")
        self.assertContains(reponse, "Activités et lieux")

    def test_animateur_sans_administration(self):
        for profil in ("animateur",):
            client = Client()
            connecter(client, creer_agent(profil))
            self.assertEqual(client.get("/administration/").status_code, 403, profil)


class Collegues(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur")
        self.client = Client()
        connecter(self.client, self.admin)

    def test_ajouter_un_collegue_recapitulatif_puis_invitation(self):
        donnees = {"nom_complet": "Inès Morin", "email": "ines@exemple.fr", "mode_connexion": "local",
                   "profil": ModeleDroits.objects.get(code="agent").pk}
        recap = self.client.post("/administration/collegues/ajouter/", donnees)
        self.assertContains(recap, "Vérifiez avant de créer le compte")
        self.assertFalse(Agent.objects.filter(email="ines@exemple.fr").exists())
        reponse = self.client.post("/administration/collegues/ajouter/", {**donnees, "confirme": "1"})
        self.assertContains(reponse, "Le compte est créé")
        agent = Agent.objects.get(email="ines@exemple.fr")
        self.assertEqual(agent.profil.code, "agent")
        self.assertTrue(agent.comptes)  # profil Agent : gère les comptes des collègues (version 1.27.1)
        self.assertFalse(agent.journal or agent.parametres or agent.donnees_personnelles)
        self.assertContains(reponse, "va recevoir dans la minute un e-mail")
        self.assertEqual(len(mail.outbox), 0)  # mis en file : il part avec la minuterie d'envoi
        emails.envoyer_file()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/connexion/mot-de-passe/", mail.outbox[0].body)
        self.assertTrue(Evenement.objects.filter(action="compte_cree", cible_agent=agent).exists())

    def test_adresse_deja_prise(self):
        reponse = self.client.post("/administration/collegues/ajouter/", {
            "nom_complet": "X", "email": self.admin.email, "mode_connexion": "local",
            "profil": ModeleDroits.objects.get(code="agent").pk,
        })
        self.assertContains(reponse, "Un compte existe déjà")

    def test_droits_par_secteur_et_coordonnees(self):
        agent = creer_agent("agent")
        mda = ensemble("Maison des Aînés")
        gym = creer_activite("Gym douce", ens=mda)
        num = creer_activite("Atelier numérique", ens=ensemble("Université du Temps de Vivre"))
        page = self.client.get(f"/administration/collegues/{agent.uuid}/droits/")
        self.assertContains(page, "Exceptions par site ou activité")
        self.assertContains(page, "Gym douce")
        self.client.post(f"/administration/collegues/{agent.uuid}/droits/", {
            "niveau_general": "aucun", "acces_coordonnees": "secteurs", "participants": "lecture",
            "peut_pointer": "on", f"ens_{mda.id}": "lecture", f"act_{gym.id}": "modification",
            f"act_{num.id}": "",
        })
        agent.refresh_from_db()
        d = Droits(agent)
        self.assertEqual(d.niveau_activite(gym), "modification")
        self.assertEqual(d.niveau_activite(num), "aucun")
        self.assertEqual(agent.acces_coordonnees, "secteurs")
        self.assertFalse(agent.statistiques)
        self.assertTrue(agent.profil_ajuste)
        self.assertEqual(DroitSecteur.objects.filter(agent=agent).count(), 2)
        evenement = Evenement.objects.get(action="droits_modifies")
        self.assertEqual(evenement.details["niveau_general"], {"avant": "modification", "apres": "aucun"})

    def test_appliquer_un_profil_prereglé(self):
        agent = creer_agent("agent")
        DroitSecteur.objects.create(agent=agent, ensemble=ensemble(), niveau="lecture")
        self.client.post(f"/administration/collegues/{agent.uuid}/droits/", {"modele": "animateur"})
        agent.refresh_from_db()
        self.assertEqual(agent.profil.code, "animateur")
        self.assertEqual(agent.niveau_general, "lecture")
        self.assertFalse(agent.droits_secteurs.exists())

    def test_garde_fou_dernier_gestionnaire_des_comptes(self):
        Agent.objects.exclude(pk=self.admin.pk).update(comptes=False)
        with self.assertRaises(comptes.ErreurCompte):
            comptes.regler_droits(self.admin, self.admin, {"comptes": False}, {})
        with self.assertRaises(comptes.ErreurCompte):
            comptes.activer(self.admin, self.admin, False)

    def test_desactiver_et_reinitialiser(self):
        agent = creer_agent()
        agent.totp_secret = "JBSWY3DPEHPK3PXP"
        agent.totp_confirme_le = self.maintenant
        agent.save()
        self.assertContains(self.client.get(f"/administration/collegues/{agent.uuid}/desactiver/"),
                            "Désactiver ce compte ?")
        self.client.post(f"/administration/collegues/{agent.uuid}/desactiver/")
        self.client.post(f"/administration/collegues/{agent.uuid}/reinitialiser/")
        agent.refresh_from_db()
        self.assertFalse(agent.is_active)
        self.assertFalse(agent.a_double_authentification)
        self.client.post(f"/administration/collegues/{agent.uuid}/reactiver/")
        agent.refresh_from_db()
        self.assertTrue(agent.is_active)

    def test_modifier_un_profil_prereglé(self):
        self.client.post("/administration/profils/agent/", {
            "nom": ModeleDroits.objects.get(code="agent").nom,
            "niveau_general": "modification", "acces_coordonnees": "toutes", "participants": "modification",
            "peut_pointer": "on", "statistiques": "on", "referentiels": "on", "parametres": "on", "journal": "on",
            "donnees_personnelles": "on", "double_authentification": "on",  # « comptes » décoché exprès
        })
        self.assertFalse(ModeleDroits.objects.get(code="agent").comptes)

    def test_modifier_identite(self):
        agent = creer_agent()
        self.client.post(f"/administration/collegues/{agent.uuid}/identite/", {
            "nom_complet": "Nouveau Nom", "email": "nouveau@exemple.fr", "mode_connexion": "local",
        })
        agent.refresh_from_db()
        self.assertEqual((agent.nom_complet, agent.email), ("Nouveau Nom", "nouveau@exemple.fr"))


class ParametresEtJournal(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur", nom="Hélène Admin"))

    def test_regler_les_parametres(self):
        page = self.client.get("/administration/parametres/")
        self.assertContains(page, "sont réglés par le délégué à la protection des données")
        self.assertNotContains(page, "conservation_participants_mois")
        self.client.post("/administration/parametres/", {
            "nom_service": "Service Seniors", "adresse_service": "seniors@exemple.fr", "delai_retrait_heures": "48",
            "seuil_absences": "4", "periode_absences": "annee_civile", "inactivite_minutes": "90", "marge_hors_reseau_heures": "2",
            "creation_rapide_pointage": "on", "attente_valable_apres_seuil": "on",
            "renouvellement_jour": "10", "renouvellement_mois": "12", "rappel_renouvellement_jour": "20",
            "rappel_renouvellement_mois": "12", "rappel_renouvellement_destinataires": "comptes", "conservation_participants_mois": "24",
            "mention_information": "Qui est responsable de vos données ?\nLa Ville.",
        })
        p = Parametres.charger()
        self.assertEqual((p.delai_retrait_heures, p.seuil_absences, p.inactivite_minutes), (48, 4, 90))
        self.assertTrue(p.creation_rapide_pointage)
        self.assertEqual((p.renouvellement_jour, p.renouvellement_mois), (10, 12))
        self.assertTrue(Evenement.objects.filter(action="parametres_modifies").exists())

    def test_contact_technique_et_suppleant_regles_par_le_service(self):
        # Vide : un rappel aux administrateurs seulement, rien d'inventé.
        page = self.client.get("/administration/")
        self.assertContains(page, "Le contact technique n’est pas renseigné")
        self.assertNotContains(page, "[à compléter]")
        self.client.post("/administration/parametres/", {
            "nom_service": "Service Seniors", "contact_technique": "Prestataire Exemple, 01 00 00 00 00",
            "suppleant_technique": "Suppléant Exemple, suppleant@exemple.fr", "delai_retrait_heures": "24",
            "seuil_absences": "3", "periode_absences": "annee_civile", "inactivite_minutes": "90", "marge_hors_reseau_heures": "2",
            "attente_valable_apres_seuil": "on", "renouvellement_jour": "15", "renouvellement_mois": "12",
            "rappel_renouvellement_jour": "20", "rappel_renouvellement_mois": "12",
            "rappel_renouvellement_destinataires": "comptes", "conservation_participants_mois": "24",
            "mention_information": "Qui est responsable de vos données ?\nLa Ville.",
        })
        p = Parametres.charger()
        self.assertEqual(p.contact_technique, "Prestataire Exemple, 01 00 00 00 00")
        page = self.client.get("/administration/")
        self.assertContains(page, "Prestataire Exemple, 01 00 00 00 00")
        self.assertContains(page, "Suppléant Exemple")
        self.assertNotContains(page, "n’est pas renseigné")

    def test_textes_des_emails_modifiables(self):
        self.client.post("/administration/e-mails/seance_annulee/", {
            "sujet": "Annulation : {activite}", "corps": "Bonjour {prenom}, c'est annulé.", "actif": "on",
            "copie_service": "on",
        })
        self.assertEqual(ModeleEmail.objects.get(code="seance_annulee").sujet, "Annulation : {activite}")

    def test_journal_filtres(self):
        Evenement.objects.create(categorie="fiche", action="x", resume="Fiche créée", agent_libelle="Claire")
        Evenement.objects.create(categorie="pointage", action="y", resume="Pointage validé", agent_libelle="Julien")
        reponse = self.client.get("/administration/journal/?categorie=pointage")
        self.assertContains(reponse, "Pointage validé")
        self.assertNotContains(reponse, "Fiche créée")
        self.assertEqual(self.client.get("/administration/journal/?debut=2026-11-01&fin=2026-11-30").status_code, 200)

    def test_donnees_personnelles_export_et_anonymisation(self):
        p = creer_participant(nom="Dupont", prenom="Bernard")
        copie = self.client.post(f"/administration/donnees-personnelles/{p.uuid}/", {"action": "copie"})
        self.assertEqual(copie["Content-Type"], "text/html; charset=utf-8")
        self.assertContains(copie, "Dupont")
        confirmation = self.client.post(f"/administration/donnees-personnelles/{p.uuid}/", {"action": "anonymiser"})
        self.assertContains(confirmation, "ne peut pas être annulée")
        self.client.post(f"/administration/donnees-personnelles/{p.uuid}/",
                         {"action": "anonymiser", "confirme": "1", "identite_verifiee": "1"})
        p.refresh_from_db()
        self.assertEqual(p.nom, "Anonyme")
