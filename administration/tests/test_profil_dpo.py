"""Version 1.4.2 : profil DPO, « seul l'administrateur » pour les comptes DPO et administrateurs, demandes des
personnes sur leurs données depuis leur lien personnel (comme dans l'outil du conservatoire)."""

import datetime as dt

from django.core import mail
from django.test import Client, TestCase

from core import timeutils
from core.models import Agent, DemandeDonnees, Evenement, ModeleDroits, Niveau, Parametres
from core.permissions import Droits, est_administrateur, peut_donner_droits, peut_gerer_compte
from core.services import conservation, demandes_donnees, emails, rgpd
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent, creer_participant, ouvrir_lien

T = DemandeDonnees.Type


def droits_post(r, **changes):
    """Données d'envoi du formulaire de droits (cases cochées = « on »)."""
    donnees = {}
    for champ, valeur in {**r.droits_dict(), **changes}.items():
        if isinstance(valeur, bool):
            if valeur:
                donnees[champ] = "on"
        else:
            donnees[champ] = valeur
    return donnees


class ProfilDpo(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.dpo = creer_agent("dpo", nom="Delphine Dpo")
        self.client = Client()
        connecter(self.client, self.dpo)

    def test_profil_de_depart(self):
        profil = ModeleDroits.objects.get(code="dpo")
        self.assertEqual(profil.nom, "DPO")
        self.assertTrue(profil.double_authentification)
        self.assertEqual((profil.niveau_general, profil.participants, profil.acces_coordonnees),
                         (Niveau.AUCUN, Niveau.AUCUN, "aucune"))
        self.assertTrue(profil.donnees_personnelles)
        for champ in ("peut_pointer", "statistiques", "referentiels", "parametres", "journal", "comptes"):
            self.assertFalse(getattr(profil, champ), champ)

    def test_arrive_directement_sur_l_administration(self):
        self.assertRedirects(self.client.get("/accueil/"), "/administration/", fetch_redirect_response=False)
        page = self.client.get("/administration/")
        self.assertContains(page, "Répondre à une demande sur les données personnelles")
        self.assertEqual([e[0] for e in Droits(self.dpo).menu()], ["administration"])
        self.assertNotContains(page, "Rechercher ou créer une fiche")
        self.assertNotContains(page, "Voir les absences répétées")

    def test_ni_seances_ni_fiches_ni_statistiques_ni_comptes(self):
        # Le journal lui est ouvert, mais seulement la catégorie « Données personnelles » (RGP-08,
        # core/tests/test_donnees_conservation.py).
        for adresse in ("/activites/", "/participants/", "/participants/absences-repetees/", "/statistiques/",
                        "/administration/collegues/", "/administration/parametres/",
                        "/administration/activites/"):
            reponse = self.client.get(adresse)
            self.assertIn(reponse.status_code, (302, 403), adresse)
            if reponse.status_code == 302:
                self.assertNotIn(reponse["Location"], ("/activites/", "/participants/", "/statistiques/"))

    def test_donnees_personnelles_accessibles(self):
        personne = creer_participant(nom="Martin", prenom="Rose")
        self.assertContains(self.client.get("/administration/donnees-personnelles/"), "MARTIN Rose")
        self.assertContains(self.client.get(f"/administration/donnees-personnelles/{personne.uuid}/"),
                            "Données personnelles de Rose Martin")


class QuiRegleQui(TestAvecHeure):
    """Seul l'administrateur crée les comptes DPO et touche aux comptes administrateurs ; une autre personne qui gère
    les comptes ne donne jamais plus de droits qu'elle n'en a."""

    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Alice Admin")
        self.gestion = creer_agent("gestionnaire", nom="Gaston Gestion", comptes=True)
        self.dpo = creer_agent("dpo", nom="Delphine Dpo")
        self.animateur = creer_agent("animateur", nom="Anne Animatrice")
        self.client = Client()
        connecter(self.client, self.gestion)

    def test_regles(self):
        dpo = ModeleDroits.objects.get(code="dpo")
        self.assertTrue(est_administrateur(self.admin))
        # Version 1.27.1 : le profil Agent gère les comptes des collègues ; comme le profil Responsable, donné par
        # l'administrateur, il ne règle ni les administrateurs, ni les DPO, ni les responsables.
        agent = creer_agent("agent")
        self.assertTrue(peut_gerer_compte(agent, creer_agent("agent")))
        chef = creer_agent("responsable")
        self.assertFalse(est_administrateur(chef))
        self.assertTrue(peut_gerer_compte(chef, agent))
        self.assertTrue(peut_gerer_compte(chef, creer_agent("animateur")))
        self.assertTrue(peut_donner_droits(chef, ModeleDroits.objects.get(code="agent")))
        self.assertTrue(peut_gerer_compte(chef, self.gestion))
        for compte in (self.admin, self.dpo, chef, creer_agent("responsable")):
            self.assertFalse(peut_gerer_compte(chef, compte), compte)
        for code in ("dpo", "administrateur", "responsable"):
            self.assertFalse(peut_donner_droits(chef, ModeleDroits.objects.get(code=code)), code)
        self.assertFalse(est_administrateur(self.gestion))
        self.assertTrue(peut_donner_droits(self.admin, dpo))
        self.assertFalse(peut_donner_droits(self.gestion, dpo))
        self.assertFalse(peut_donner_droits(self.gestion, ModeleDroits.objects.get(code="administrateur")))
        self.assertTrue(peut_donner_droits(self.gestion, ModeleDroits.objects.get(code="animateur")))
        self.assertTrue(peut_gerer_compte(self.admin, self.dpo))
        self.assertTrue(peut_gerer_compte(self.gestion, self.animateur))
        for compte in (self.admin, self.dpo, self.gestion):
            self.assertFalse(peut_gerer_compte(self.gestion, compte), compte)
        self.assertFalse(peut_gerer_compte(self.animateur, self.animateur))  # ne gère pas les comptes

    def test_ajouter_un_collegue_sans_dpo_ni_administrateur(self):
        page = self.client.get("/administration/collegues/ajouter/")
        self.assertContains(page, "Animateur")
        self.assertNotContains(page, ">DPO<")
        codes = {m.code for m in page.context["form"].fields["profil"].queryset}
        self.assertNotIn("dpo", codes)
        self.assertNotIn("administrateur", codes)
        self.assertNotIn("responsable", codes)  # donné par l'administrateur seulement
        reponse = self.client.post("/administration/collegues/ajouter/", {
            "nom_complet": "Paul Pirate", "email": "paul@exemple.fr", "mode_connexion": "local",
            "profil": ModeleDroits.objects.get(code="dpo").pk, "confirme": "1",
        })
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(Agent.objects.filter(email="paul@exemple.fr").exists())

    def test_l_administrateur_cree_un_compte_dpo(self):
        client = Client()
        connecter(client, self.admin)
        page = client.get("/administration/collegues/ajouter/")
        self.assertIn("dpo", {m.code for m in page.context["form"].fields["profil"].queryset})
        client.post("/administration/collegues/ajouter/", {
            "nom_complet": "Didier Dpo", "email": "didier@exemple.fr", "mode_connexion": "local",
            "profil": ModeleDroits.objects.get(code="dpo").pk, "confirme": "1",
        })
        self.assertEqual(Agent.objects.get(email="didier@exemple.fr").profil.code, "dpo")

    def test_comptes_administrateur_dpo_et_le_sien_en_lecture(self):
        for compte in (self.admin, self.dpo, self.gestion):
            fiche = self.client.get(f"/administration/collegues/{compte.uuid}/")
            self.assertEqual(fiche.status_code, 200)
            self.assertNotContains(fiche, "Changer les droits")
            for suite in ("droits/", "identite/", "desactiver/", "renvoyer/"):
                self.assertEqual(self.client.get(f"/administration/collegues/{compte.uuid}/{suite}").status_code,
                                 403, (compte, suite))
            self.assertEqual(self.client.post(f"/administration/collegues/{compte.uuid}/desactiver/").status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertContains(self.client.get("/administration/collegues/"), "Administrateur seulement")

    def test_ne_donne_pas_les_donnees_personnelles_ni_plus_que_ses_droits(self):
        adresse = f"/administration/collegues/{self.animateur.uuid}/droits/"
        self.assertEqual(self.client.get(adresse).status_code, 200)
        page = self.client.post(adresse, droits_post(self.animateur, donnees_personnelles=True))
        self.assertContains(page, "seul l’administrateur donne")
        page = self.client.post(adresse, droits_post(self.animateur, parametres=True))  # il ne l'a pas
        self.assertContains(page, "seul l’administrateur donne")
        self.client.post(adresse, {"modele": "dpo"})
        self.animateur.refresh_from_db()
        self.assertFalse(self.animateur.donnees_personnelles)
        self.assertFalse(self.animateur.parametres)
        # Ce qu'il a lui-même : accepté.
        self.client.post(adresse, droits_post(self.animateur, statistiques=True))
        self.animateur.refresh_from_db()
        self.assertTrue(self.animateur.statistiques)

    def test_profils_dpo_et_administrateur_reserves(self):
        for code in ("dpo", "administrateur"):
            reponse = self.client.get(f"/administration/profils/{code}/")
            self.assertRedirects(reponse, "/administration/profils/", fetch_redirect_response=False)
            self.client.post(f"/administration/profils/{code}/supprimer/")
            self.assertTrue(ModeleDroits.objects.filter(code=code).exists())
        connecter(self.client, creer_agent("responsable"))  # un agent ne crée aucun profil
        page = self.client.post("/administration/profils/creer/", {
            "nom": "DPO bis", **droits_post(ModeleDroits.objects.get(code="dpo")), "double_authentification": "on"})
        self.assertContains(page, "seul l’administrateur donne")
        self.assertFalse(ModeleDroits.objects.filter(nom="DPO bis").exists())

    def test_il_reste_toujours_un_administrateur(self):
        from core.services import comptes
        Agent.objects.filter(profil__code="agent").delete()
        with self.assertRaisesMessage(comptes.ErreurCompte, "au moins un administrateur"):
            comptes.regler_droits(self.admin, self.admin, {"statistiques": False}, {})
        self.admin.refresh_from_db()
        self.assertTrue(est_administrateur(self.admin))
        autre = creer_agent("administrateur")
        comptes.regler_droits(self.admin, self.admin, {"statistiques": False}, {})  # un autre reste : accepté
        with self.assertRaisesMessage(comptes.ErreurCompte, "au moins un administrateur"):
            comptes.activer(self.admin, autre, False)

    def test_un_dpo_n_est_jamais_propose_comme_animateur(self):
        from administration.forms_referentiels import ActiviteForm
        form = ActiviteForm()
        self.assertNotIn(self.dpo, form.fields["animateurs"].queryset)
        self.assertIn(self.animateur, form.fields["animateurs"].queryset)

    def test_l_administrateur_peut_tout_regler(self):
        client = Client()
        connecter(client, self.admin)
        self.assertEqual(client.get(f"/administration/collegues/{self.dpo.uuid}/droits/").status_code, 200)
        self.assertEqual(client.get("/administration/profils/dpo/").status_code, 200)


class DemandesParLeLienPersonnel(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Alice Admin", email="alice@exemple.fr")
        self.dpo = creer_agent("dpo", nom="Delphine Dpo", email="dpo@exemple.fr")
        creer_agent("gestionnaire", email="gestion@exemple.fr")
        self.rose = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        self.lien = ouvrir_lien(self.client, self.rose)
        self.adresse = "/annuler/mes-donnees/"

    def envoyer(self, type_demande, precisions=""):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.adresse, {"type": type_demande, "precisions": precisions,
                                                   "personne": str(self.rose.uuid)})

    def test_lien_vers_la_page_depuis_l_annulation(self):
        page = self.client.get("/annuler/")
        self.assertContains(page, self.adresse)
        page = self.client.get(self.adresse)
        self.assertContains(page, "Mes données personnelles")
        self.assertContains(page, "Faire effacer mes données")
        self.assertEqual(page["Cache-Control"], "no-store")

    def test_demande_envoyee_et_dpo_prevenu_sans_nom(self):
        reponse = self.envoyer(T.COPIE)
        self.assertEqual(reponse.status_code, 302)
        demande = DemandeDonnees.objects.get()
        self.assertEqual((demande.participant, demande.type), (self.rose, T.COPIE))
        self.assertContains(self.client.get(reponse["Location"]), "Votre demande est envoyée")
        self.assertEqual(len(mail.outbox), 0)  # mis en file : rien ne part pendant la requête de la personne
        emails.envoyer_file()
        destinataires = sorted(m.to[0] for m in mail.outbox)
        self.assertEqual(destinataires, ["alice@exemple.fr", "dpo@exemple.fr"])  # pas le gestionnaire
        for message in mail.outbox:
            self.assertNotIn("Rose", message.body)
            self.assertNotIn("rose@exemple.fr", message.body)
            self.assertIn("10/12/2026", message.body)  # réponse dans le mois
        self.assertTrue(Evenement.objects.filter(action="demande_donnees_recue", participant=self.rose).exists())
        # Deuxième envoi identique : pas de doublon.
        reponse = self.envoyer(T.COPIE)
        self.assertEqual(DemandeDonnees.objects.count(), 1)
        self.assertContains(self.client.get(reponse["Location"]), "Vous avez déjà envoyé cette demande")
        self.assertContains(self.client.get(self.adresse), "En cours")

    def test_correction_sans_precision_refusee(self):
        page = self.envoyer(T.CORRECTION)
        self.assertEqual(page.status_code, 400)
        self.assertContains(page, "Indiquez ce qu’il faut corriger.", status_code=400)
        self.assertFalse(DemandeDonnees.objects.exists())
        self.envoyer(T.CORRECTION, "Mon nom s'écrit Martín.\x07")
        self.assertEqual(DemandeDonnees.objects.get().precisions, "Mon nom s'écrit Martín.")

    def test_choix_invalide_et_limite_par_heure(self):
        self.assertEqual(self.envoyer("tout").status_code, 400)
        for _ in range(demandes_donnees.LIMITE_PAR_HEURE):
            DemandeDonnees.objects.create(participant=self.rose, type=T.COPIE, recue_le=timeutils.now(),
                                          traitee_le=timeutils.now())
        reponse = self.envoyer(T.EFFACEMENT)
        self.assertContains(self.client.get(reponse["Location"]), "Réessayez dans une heure")
        self.assertFalse(DemandeDonnees.objects.filter(type=T.EFFACEMENT).exists())

    def test_lien_faux_anonymise_desactive(self):
        self.assertEqual(self.client.get("/annuler/" + "x" * 43 + "/mes-donnees/").status_code, 404)
        # Annulation par lien désactivée, fiche désactivée : le droit sur ses données reste.
        Parametres.objects.update(annulation_par_lien=False)
        self.rose.actif = False
        self.rose.save()
        self.assertContains(self.client.get(self.adresse), "Faire une demande")
        self.envoyer(T.EFFACEMENT)
        self.assertTrue(DemandeDonnees.objects.exists())
        rgpd.anonymiser(self.dpo, self.rose)
        self.assertEqual(self.client.get(self.adresse).status_code, 403)  # session fermée
        self.assertEqual(self.client.get(f"{self.lien}mes-donnees/").status_code, 404)

    def test_traitement_dans_l_administration(self):
        self.envoyer(T.CORRECTION, "Nouveau téléphone : 06 00 00 00 00")
        client = Client()
        connecter(client, self.dpo)
        self.assertContains(client.get("/administration/"), "1 demande reçue à traiter")
        liste = client.get("/administration/donnees-personnelles/")
        self.assertContains(liste, "Demandes reçues à traiter")
        self.assertContains(liste, "Correction d’une information")
        fiche_url = f"/administration/donnees-personnelles/{self.rose.uuid}/"
        self.assertContains(client.get(fiche_url), "Nouveau téléphone")
        client.post(fiche_url, {"action": "reponse_envoyee", "demande": str(DemandeDonnees.objects.get().uuid)})
        demande = DemandeDonnees.objects.get()
        self.assertIsNotNone(demande.traitee_le)
        self.assertEqual((demande.traitee_par, demande.precisions), (self.dpo, ""))
        self.assertNotContains(client.get("/administration/donnees-personnelles/"), "Demandes reçues à traiter")
        self.assertContains(self.client.get(self.adresse), "Traitée le")

    def test_copie_puis_reponse_envoyee_anonymisation_efface(self):
        self.envoyer(T.COPIE)
        self.envoyer(T.EFFACEMENT)
        client = Client()
        connecter(client, self.dpo)
        fiche_url = f"/administration/donnees-personnelles/{self.rose.uuid}/"
        copie = client.post(fiche_url, {"action": "copie"})
        self.assertContains(copie, "Vos demandes sur vos données")
        # Préparer la copie ne traite pas la demande : bouton « Réponse envoyée » une fois la copie remise (RGP-11).
        self.assertIsNone(DemandeDonnees.objects.get(type=T.COPIE).traitee_le)
        client.post(fiche_url, {"action": "reponse_envoyee", "demande": str(DemandeDonnees.objects.get(type=T.COPIE).uuid)})
        self.assertIsNotNone(DemandeDonnees.objects.get(type=T.COPIE).traitee_le)
        self.assertIsNone(DemandeDonnees.objects.get(type=T.EFFACEMENT).traitee_le)
        rgpd.anonymiser(self.dpo, self.rose)
        self.assertFalse(DemandeDonnees.objects.exists())

    def test_retard_et_date_limite(self):
        demande = DemandeDonnees.objects.create(participant=self.rose, type=T.COPIE,
                                                recue_le=timeutils.aware(dt.datetime(2026, 1, 31, 10, 0)))
        self.assertEqual(demandes_donnees.repondre_avant(demande.recue_le), dt.date(2026, 2, 28))
        self.assertTrue(demandes_donnees.en_retard(demande, dt.date(2026, 3, 1)))
        self.assertFalse(demandes_donnees.en_retard(demande, dt.date(2026, 2, 28)))
        client = Client()
        connecter(client, self.dpo)
        self.assertContains(client.get("/administration/donnees-personnelles/"), "En retard")

    def test_conservation_garde_les_demandes_en_attente(self):
        ancienne = timeutils.aware(dt.datetime(2024, 1, 5, 10, 0))
        DemandeDonnees.objects.create(participant=self.rose, type=T.COPIE, recue_le=ancienne, traitee_le=ancienne)
        attente = DemandeDonnees.objects.create(participant=self.rose, type=T.EFFACEMENT, recue_le=ancienne)
        rapport = conservation.appliquer()
        self.assertEqual(rapport["demandes"], 1)
        self.assertEqual(list(DemandeDonnees.objects.all()), [attente])

    def test_une_demande_a_la_fois(self):
        self.envoyer(T.COPIE)
        self.envoyer(T.EFFACEMENT)
        client = Client()
        connecter(client, self.dpo)
        copie = DemandeDonnees.objects.get(type=T.COPIE)
        client.post(f"/administration/donnees-personnelles/{self.rose.uuid}/",
                    {"action": "reponse_envoyee", "demande": str(copie.uuid)})
        self.assertIsNotNone(DemandeDonnees.objects.get(type=T.COPIE).traitee_le)
        self.assertIsNone(DemandeDonnees.objects.get(type=T.EFFACEMENT).traitee_le)


class PageVosDonnees(TestCase):
    def test_dit_comment_exercer_ses_droits(self):
        page = self.client.get("/vos-donnees/")
        self.assertContains(page, "Pour exercer vos droits")
        self.assertContains(page, "Demander mes données ou leur effacement")


class VoirCommeLeDpo(TestAvecHeure):
    def test_l_administrateur_voit_l_outil_comme_le_dpo(self):
        admin = creer_agent("administrateur")
        personne = creer_participant(nom="Martin", prenom="Rose")
        client = Client()
        connecter(client, admin)
        client.post("/administration/voir-comme/", {"profil": "dpo"})
        self.assertRedirects(client.get("/accueil/"), "/administration/", fetch_redirect_response=False)
        page = client.get("/administration/")
        self.assertContains(page, "Aperçu")
        self.assertContains(page, "Répondre à une demande sur les données personnelles")
        self.assertNotContains(page, "Ajouter un collègue")
        fiche = f"/administration/donnees-personnelles/{personne.uuid}/"
        self.assertEqual(client.get(fiche).status_code, 200)
        self.assertEqual(client.get(f"{fiche}?action=exporter").status_code, 403)
        self.assertEqual(client.post(fiche, {"action": "copie"}).status_code, 403)

    def test_un_gestionnaire_sans_donnees_personnelles_ne_voit_pas_comme_le_dpo(self):
        gestion = creer_agent("gestionnaire", comptes=True)
        client = Client()
        connecter(client, gestion)
        client.post("/administration/voir-comme/", {"profil": "dpo"})
        self.assertNotContains(client.get("/administration/collegues/"), "Aperçu : vous voyez")


class MigrationAgentSansDonneesPersonnelles(TestCase):
    """Migration core 0028 (1.4.3), rejouée sur des comptes « Agent » qui avaient encore tous les droits."""

    def setUp(self):
        import importlib

        from django.apps import apps

        self.module = importlib.import_module("core.migrations.0028_agent_sans_donnees_personnelles")
        self.apps = apps
        importlib.import_module("core.migrations.0048_agent_gere_les_comptes").retirer(apps, None)
        importlib.import_module("core.migrations.0036_droits_resserres").rendre(apps, None)  # état d’avant la 1.8.0
        self.module.rendre(apps, None)  # état d'avant la 1.4.3
        self.agent = creer_agent("agent")
        self.assertTrue(self.agent.donnees_personnelles)

    def test_avec_un_administrateur_les_agents_perdent_les_donnees_personnelles(self):
        admin = creer_agent("administrateur")
        self.module.retirer(self.apps, None)
        self.agent.refresh_from_db()
        admin.refresh_from_db()
        self.assertFalse(self.agent.donnees_personnelles)
        self.assertFalse(self.agent.profil_ajuste)
        self.assertTrue(admin.donnees_personnelles)
        self.assertFalse(ModeleDroits.objects.get(code="agent").donnees_personnelles)
        self.module.rendre(self.apps, None)
        self.agent.refresh_from_db()
        self.assertTrue(self.agent.donnees_personnelles)

    def test_sans_administrateur_les_comptes_gardent_leurs_droits(self):
        self.module.retirer(self.apps, None)
        self.agent.refresh_from_db()
        self.assertTrue(self.agent.donnees_personnelles)
        self.assertTrue(self.agent.profil_ajuste)
        self.assertTrue(est_administrateur(self.agent))
        self.module.rendre(self.apps, None)
        self.agent.refresh_from_db()
        self.assertFalse(self.agent.profil_ajuste)
