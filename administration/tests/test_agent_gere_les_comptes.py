"""Version 1.27.1 : le profil « Agent » crée et règle les comptes de ses collègues sans passer par la DSI, sans jamais
donner plus de droits qu'il n'en a, ni toucher aux comptes administrateurs, DPO et responsables."""

import datetime as dt
from importlib import import_module
from unittest import mock

from django.apps import apps as apps_reelles
from django.test import Client
from django.utils import timezone

from core.models import (
    CHAMPS_DROITS,
    Activite,
    Agent,
    DroitSecteur,
    EmailEnFile,
    Evenement,
    ModeConnexion,
    ModeleDroits,
)
from core.permissions import Droits, peut_donner_droits, peut_gerer_compte, peut_modifier_profil, peut_regler_profils
from core.services import comptes, emails_agents
from core.tests.fabriques import TestAvecHeure, connecter, creer_activite, creer_agent, ensemble

RESERVES = ("administrateur", "dpo", "responsable")


def profil(code):
    return ModeleDroits.objects.get(code=code)


class AgentGereLesComptes(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Alice Admin")
        self.moi = creer_agent("agent", nom="Claire Fabre")
        self.collegue = creer_agent("agent", nom="Karim Collègue", email="karim@exemple.fr")
        self.client = Client()
        connecter(self.client, self.moi)

    def ajouter(self, code, email="ines@exemple.fr"):
        return self.client.post("/administration/collegues/ajouter/", {
            "nom_complet": "Inès Morin", "email": email, "mode_connexion": "local", "profil": profil(code).pk,
            "confirme": "1",
        })

    def test_agent_cree_les_comptes_de_ses_collegues(self):
        page = self.client.get("/administration/collegues/ajouter/")
        proposes = {m.code for m in page.context["form"].fields["profil"].queryset}
        self.assertEqual(proposes, {"agent", "gestionnaire", "animateur"})
        for code in ("agent", "gestionnaire", "animateur"):
            self.assertContains(self.ajouter(code, f"{code}@nouveau.fr"), "Le compte est créé")
            nouveau = Agent.objects.get(email=f"{code}@nouveau.fr")
            self.assertEqual(nouveau.droits_dict(), profil(code).droits_dict())
            self.assertTrue(EmailEnFile.objects.filter(destinataire=nouveau.email).exists())
            self.assertEqual(Evenement.objects.get(action="compte_cree", cible_agent=nouveau).agent, self.moi)

    def test_agent_ne_cree_ni_administrateur_ni_dpo_ni_responsable(self):
        for code in RESERVES:
            self.assertFalse(peut_donner_droits(self.moi, profil(code)), code)
            self.ajouter(code)
            self.assertFalse(Agent.objects.filter(email="ines@exemple.fr").exists(), code)
            with self.assertRaises(comptes.ErreurCompte):
                comptes.creer(self.moi, "ines@exemple.fr", "Inès Morin", profil(code))

    def test_agent_ne_touche_ni_aux_comptes_reserves_ni_au_sien(self):
        for compte in (self.admin, creer_agent("dpo"), creer_agent("responsable"), self.moi):
            self.assertFalse(peut_gerer_compte(self.moi, compte))
            for page in ("droits", "identite", "desactiver", "reinitialiser", "renvoyer", "fermer-sessions"):
                adresse = f"/administration/collegues/{compte.uuid}/{page}/"
                self.assertEqual(self.client.post(adresse, {"modele": "agent"}).status_code, 403, adresse)
            self.assertTrue(Agent.objects.get(pk=compte.pk).is_active)

    def test_agent_ne_donne_pas_un_droit_qu_il_n_a_pas(self):
        for champ in ("journal", "parametres", "donnees_personnelles"):
            with self.assertRaises(comptes.ErreurCompte):
                comptes.regler_droits(self.moi, self.collegue, {champ: True}, {})
            self.assertFalse(getattr(Agent.objects.get(pk=self.collegue.pk), champ), champ)
        for code in RESERVES:
            self.client.post(f"/administration/collegues/{self.collegue.uuid}/droits/", {"modele": code})
            self.assertEqual(Agent.objects.get(pk=self.collegue.pk).profil.code, "agent")

    def test_agent_regle_et_desactive_un_collegue_sans_changer_son_adresse(self):
        self.client.post(f"/administration/collegues/{self.collegue.uuid}/droits/", {"modele": "animateur"})
        self.collegue.refresh_from_db()
        self.assertEqual(self.collegue.profil.code, "animateur")
        self.client.post(f"/administration/collegues/{self.collegue.uuid}/identite/", {
            "nom_complet": "Karim Collègue", "email": "claire@ailleurs.fr", "mode_connexion": "local"})
        self.client.post(f"/administration/collegues/{self.collegue.uuid}/desactiver/")
        self.collegue.refresh_from_db()
        self.assertEqual(self.collegue.email, "karim@exemple.fr")
        self.assertFalse(self.collegue.is_active)

    def test_agent_limite_a_un_site_ne_cree_pas_un_agent_de_tous_les_sites(self):
        Agent.objects.filter(pk=self.moi.pk).update(niveau_general="aucun")
        DroitSecteur.objects.create(agent=self.moi, ensemble=ensemble(), niveau="modification")
        self.moi.refresh_from_db()
        self.assertFalse(peut_donner_droits(self.moi, profil("agent")))
        self.assertFalse(peut_gerer_compte(self.moi, self.collegue))
        self.assertContains(self.client.get("/administration/collegues/ajouter/"), "aucun rôle ne peut être donné")

    def test_agent_limite_donne_les_activites_de_ses_sites_seulement(self):
        """Le droit « activités et listes » se donne dans la limite de ses propres sites."""
        Agent.objects.filter(pk=self.moi.pk).update(niveau_general="lecture")
        DroitSecteur.objects.create(agent=self.moi, ensemble=ensemble(), niveau="modification")
        self.moi.refresh_from_db()
        ailleurs = creer_activite(ens=ensemble("Université du Temps de Vivre"))
        second = comptes.creer(self.moi, "second@exemple.fr", "Second", profil("animateur"))
        with self.assertRaises(comptes.ErreurCompte):
            comptes.regler_droits(self.moi, second, {"referentiels": True, "comptes": True}, {})
        # Avec un réglage par site, puis en le retirant : refusé au retrait.
        comptes.regler_droits(self.moi, second, {"referentiels": True}, {("ensemble", ensemble().pk): "lecture"})
        second.refresh_from_db()
        self.assertFalse(Droits(second).peut_regler_activite(ailleurs))
        with self.assertRaises(comptes.ErreurCompte):
            comptes.regler_droits(self.moi, second, {}, {("ensemble", ensemble().pk): None})

    def limiter_a_un_site(self):
        Agent.objects.filter(pk=self.moi.pk).update(niveau_general="lecture")
        DroitSecteur.objects.create(agent=self.moi, ensemble=ensemble(), niveau="modification")
        self.moi.refresh_from_db()

    def test_activite_avec_un_reglage_de_droits_archivee_et_non_supprimee(self):
        """Le réglage de droits d'un collègue est gardé avec son activité."""
        self.limiter_a_un_site()
        ailleurs = creer_activite(ens=ensemble("Université du Temps de Vivre"))
        jetable = creer_activite(nom="Jetable")
        second = comptes.creer(self.moi, "second@exemple.fr", "Second", profil("animateur"))
        comptes.regler_droits(self.moi, second, {"referentiels": True}, {("activite", jetable.pk): "lecture"})
        adresse = f"/administration/activites/{jetable.uuid}/"
        self.assertNotContains(self.client.get(adresse), "Supprimer l’activité</button>")
        self.assertContains(self.client.get(adresse), "réglage de droits sur cette activité")
        reponse = self.client.post(f"{adresse}supprimer/", {"action": "supprimer"}, follow=True)
        self.assertContains(reponse, "ne peut pas être supprimée")
        self.assertTrue(Activite.objects.filter(pk=jetable.pk).exists())
        self.client.post(f"{adresse}supprimer/", {"action": "archiver"})
        self.assertFalse(Activite.objects.get(pk=jetable.pk).actif)
        second.refresh_from_db()
        self.assertFalse(Droits(second).peut_regler_activite(ailleurs) or Droits(second).peut_regler_listes())

    def test_agent_limite_applique_un_profil_a_un_compte_qu_il_regle(self):
        self.limiter_a_un_site()
        second = comptes.creer(self.moi, "second@exemple.fr", "Second", profil("animateur"))
        comptes.regler_droits(self.moi, second, {"referentiels": True}, {("ensemble", ensemble().pk): "lecture"})
        comptes.appliquer_modele(self.moi, second, profil("animateur"))
        second.refresh_from_db()
        self.assertEqual(second.droits_dict(), profil("animateur").droits_dict())
        self.assertFalse(second.droits_secteurs.exists())
        for code in ("agent", *RESERVES):  # plus de droits que lui : toujours refusé, rien n'est changé
            with self.assertRaises(comptes.ErreurCompte):
                comptes.appliquer_modele(self.moi, second, profil(code))
        with self.assertRaises(comptes.ErreurCompte):
            comptes.appliquer_modele(self.moi, self.admin, profil("animateur"))

    def test_apercu_ne_montre_pas_des_sessions_refusees(self):
        """« Voir comme » : sessions et adresses IP d'un compte seulement si l'agent réel peut le régler."""
        autre = Client()
        connecter(autre, self.collegue)
        Agent.objects.filter(pk=self.moi.pk).update(acces_coordonnees="aucune")
        fiche = f"/administration/collegues/{self.collegue.uuid}/"
        self.assertNotContains(self.client.get(fiche), "Sessions ouvertes")
        self.client.post("/administration/voir-comme/", {"compte": str(self.collegue.uuid)})
        page = self.client.get(fiche)
        self.assertEqual(page.wsgi_request.user.pk, self.collegue.pk)  # l'aperçu est bien ouvert
        self.assertNotContains(page, "Sessions ouvertes")

    def test_compte_de_l_annuaire_ou_de_microsoft_rattache_une_seule_fois(self):
        Agent.objects.filter(pk=self.admin.pk).update(mode_connexion=ModeConnexion.OIDC, identifiant_externe="id-a")
        with self.assertRaisesMessage(comptes.ErreurCompte, "déjà rattaché"):
            comptes.creer(self.moi, "b@exemple.fr", "Aa", profil("agent"), ModeConnexion.OIDC, "id-a")
        with self.assertRaisesMessage(comptes.ErreurCompte, "déjà rattaché"):
            comptes.modifier_identite(creer_agent("administrateur"), self.collegue, "K", self.collegue.email,
                                      ModeConnexion.OIDC, "id-a")

    def test_sessions_et_alertes_de_securite_reservees(self):
        self.assertNotContains(self.client.get(f"/administration/collegues/{self.admin.uuid}/"), "Sessions ouvertes")
        self.assertContains(self.client.get(f"/administration/collegues/{self.collegue.uuid}/"), "Sessions ouvertes")
        self.assertNotIn(emails_agents.ALERTE_SECURITE, emails_agents.codes_visibles(Droits(self.moi)))
        for code in ("administrateur", "responsable"):
            self.assertIn(emails_agents.ALERTE_SECURITE, emails_agents.codes_visibles(Droits(creer_agent(code))))

    def test_profils_communs_regles_par_l_administrateur_ou_un_responsable(self):
        chef = creer_agent("responsable")
        self.assertTrue(peut_regler_profils(self.admin) and peut_regler_profils(chef))
        self.assertFalse(peut_regler_profils(self.moi))
        self.assertTrue(peut_modifier_profil(chef, profil("agent")))
        self.assertFalse(peut_modifier_profil(chef, profil("responsable")))
        avant = profil("animateur").droits_dict()
        page = self.client.get("/administration/profils/")
        self.assertNotContains(page, "Créer un profil")
        self.assertNotContains(page, "/administration/profils/animateur/")
        self.assertContains(self.client.get("/administration/"), "Voir qui peut faire quoi")
        for adresse in ("/administration/profils/creer/", "/administration/profils/animateur/",
                        "/administration/profils/animateur/supprimer/"):
            reponse = self.client.post(adresse, {"nom": "Pirate", "niveau_general": "modification",
                                                 "acces_coordonnees": "toutes", "participants": "modification"})
            self.assertRedirects(reponse, "/administration/profils/", fetch_redirect_response=False)
        self.assertEqual(profil("animateur").droits_dict(), avant)
        self.assertFalse(ModeleDroits.objects.filter(nom="Pirate").exists())
        with self.assertRaises(comptes.ErreurCompte):
            comptes.creer_modele(self.moi, "Pirate", "", avant)
        with self.assertRaises(comptes.ErreurCompte):
            comptes.supprimer_modele(self.moi, profil("animateur"))
        with self.assertRaises(comptes.ErreurCompte):
            comptes.modifier_modele(self.moi, profil("animateur"), avant, nom="Pirate")


class MiseAJour(TestAvecHeure):
    """Migration core 0048, seule puis à la suite de 0036 (site mis à jour depuis la 1.4.3)."""

    def setUp(self):
        super().setUp()
        self.m36 = import_module("core.migrations.0036_droits_resserres")
        self.m48 = import_module("core.migrations.0048_agent_gere_les_comptes")
        self.admin = creer_agent("administrateur")

    def comptes_de(self, agent):
        return Agent.objects.get(pk=agent.pk).comptes

    def test_memes_champs_de_droits(self):
        self.assertEqual(set(self.m48.CHAMPS), set(CHAMPS_DROITS))

    def test_depuis_la_1_4_3(self):
        ModeleDroits.objects.filter(code="agent").update(**self.m36.AGENT_AVANT, description=self.m36.ANCIENNE)
        simple, ajuste, sans = creer_agent("agent"), creer_agent("agent"), creer_agent("agent")
        Agent.objects.filter(pk=ajuste.pk).update(statistiques=False, profil_ajuste=True)
        comptes.regler_droits(self.admin, sans, {"comptes": False}, {})  # retiré par l'administrateur
        self.m36.resserrer(apps_reelles, None)
        self.assertFalse(self.comptes_de(simple) or self.comptes_de(ajuste))
        with mock.patch.object(self.m48, "_date_migration", return_value=timezone.now() + dt.timedelta(days=1)):
            self.m48.ajouter(apps_reelles, None)
        sans.refresh_from_db()
        self.assertFalse(sans.comptes)
        self.assertTrue(sans.profil_ajuste)
        for agent, attendu in ((simple, False), (ajuste, True)):
            agent.refresh_from_db()
            self.assertTrue(agent.comptes)
            self.assertFalse(agent.parametres or agent.journal or agent.donnees_personnelles)
            self.assertEqual(agent.profil_ajuste, attendu)
        self.assertEqual(profil("agent").description, self.m48.NOUVELLE)
        self.assertEqual(Evenement.objects.filter(resume=self.m48.RESUME, cible_agent=simple).count(), 1)
        self.m48.retirer(apps_reelles, None)
        self.assertFalse(profil("agent").comptes or self.comptes_de(simple) or self.comptes_de(ajuste))
        self.m48.ajouter(apps_reelles, None)  # aller, retour, aller
        self.assertTrue(self.comptes_de(simple) and self.comptes_de(ajuste))
        self.m48.retirer(apps_reelles, None)
        self.m36.rendre(apps_reelles, None)
        self.assertTrue(profil("agent").comptes and self.comptes_de(simple))

    def test_depuis_la_1_26(self):
        ModeleDroits.objects.filter(code="agent").update(comptes=False)
        simple, regle, journal = creer_agent("agent"), creer_agent("agent"), creer_agent("agent", journal=True)
        gestionnaire = creer_agent("gestionnaire")
        ancien_responsable = creer_agent("responsable")
        comptes.appliquer_modele(self.admin, ancien_responsable, profil("agent"))  # simple agent depuis la 1.26
        # Droits changés par l'administrateur depuis la mise à jour précédente : ils restent tels quels.
        Evenement.objects.create(agent_libelle="Mise à jour de l’application", categorie="compte",
                                 action="droits_modifies", resume=self.m48.RESUME_0036, cible_agent=regle,
                                 details={"comptes": {"avant": True, "apres": False}})
        comptes.regler_droits(self.admin, regle, {"statistiques": False}, {})
        with mock.patch.object(self.m48, "_date_migration", return_value=timezone.now() - dt.timedelta(days=1)):
            self.m48.ajouter(apps_reelles, None)
        self.assertTrue(profil("agent").comptes and self.comptes_de(simple) and self.comptes_de(ancien_responsable))
        for agent in (regle, journal, gestionnaire):
            self.assertFalse(self.comptes_de(agent))

    def test_droit_donne_puis_retire_par_l_administrateur_en_1_26(self):
        ModeleDroits.objects.filter(code="agent").update(comptes=False)
        agent = creer_agent("agent")
        comptes.regler_droits(self.admin, agent, {"comptes": True}, {})
        comptes.regler_droits(self.admin, agent, {"comptes": False}, {})
        with mock.patch.object(self.m48, "_date_migration", return_value=timezone.now() - dt.timedelta(days=1)):
            self.m48.ajouter(apps_reelles, None)
        self.assertFalse(self.comptes_de(agent))

    def test_retour_puis_nouvel_aller(self):
        ModeleDroits.objects.filter(code="agent").update(comptes=False)
        donne, simple = creer_agent("agent"), creer_agent("agent")
        comptes.regler_droits(self.admin, donne, {"comptes": True}, {})  # donné avant la mise à jour
        self.m48.ajouter(apps_reelles, None)
        date_0048 = timezone.now()
        retire, nouveau = creer_agent("agent"), creer_agent("agent")
        comptes.regler_droits(self.admin, retire, {"comptes": False}, {})  # retiré en 1.27
        with mock.patch.object(self.m48, "_date_migration", return_value=date_0048):
            self.m48.retirer(apps_reelles, None)
        self.assertTrue(self.comptes_de(donne))
        self.assertFalse(self.comptes_de(simple) or self.comptes_de(nouveau) or self.comptes_de(retire))
        self.m48.ajouter(apps_reelles, None)
        self.assertTrue(self.comptes_de(donne) and self.comptes_de(simple) and self.comptes_de(nouveau))
        self.assertFalse(self.comptes_de(retire))

    def test_profil_agent_avec_le_journal_inchange(self):
        ModeleDroits.objects.filter(code="agent").update(comptes=False, journal=True)
        agent = creer_agent("agent")
        self.m48.ajouter(apps_reelles, None)
        self.assertFalse(profil("agent").comptes or self.comptes_de(agent))
