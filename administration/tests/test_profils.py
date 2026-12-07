"""Profils préréglés (rôles) : créer, renommer, régler, supprimer — sans jamais retirer de droits à un compte."""

from django.test import Client

from core.models import Agent, Evenement, ModeleDroits, Niveau
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent

DROITS_ACCUEIL = {
    "niveau_general": Niveau.LECTURE, "acces_coordonnees": "toutes", "participants": Niveau.MODIFICATION,
    "peut_pointer": "on", "double_authentification": "on",
}


class ProfilsPreregles(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_creer_un_profil(self):
        self.assertContains(self.client.get("/administration/profils/"), "Créer un profil")
        reponse = self.client.post("/administration/profils/creer/", {
            "nom": "Accueil mairie annexe", "description": "Inscrit et pointe, sans statistiques.", **DROITS_ACCUEIL,
        })
        self.assertRedirects(reponse, "/administration/profils/", fetch_redirect_response=False)
        profil = ModeleDroits.objects.get(nom="Accueil mairie annexe")
        self.assertEqual(profil.code, "accueil-mairie-annexe")
        self.assertEqual((profil.niveau_general, profil.participants, profil.peut_pointer, profil.statistiques),
                         (Niveau.LECTURE, Niveau.MODIFICATION, True, False))
        self.assertTrue(Evenement.objects.filter(action="modele_droits_cree").exists())
        # Proposé ensuite quand on ajoute un collègue.
        self.assertContains(self.client.get("/administration/collegues/ajouter/"), "Accueil mairie annexe")

    def test_partir_d_un_profil_existant(self):
        page = self.client.get("/administration/profils/creer/?depuis=animateur")
        self.assertContains(page, "Droits de départ : ceux de « Animateur »")
        self.assertEqual(page.context["form"].initial, ModeleDroits.objects.get(code="animateur").droits_dict())

    def test_nom_deja_pris_refuse(self):
        nom = ModeleDroits.objects.get(code="agent").nom
        page = self.client.post("/administration/profils/creer/", {"nom": nom.upper(), **DROITS_ACCUEIL})
        self.assertContains(page, "Un profil porte déjà ce nom.")

    def test_renommer_un_profil(self):
        profil = ModeleDroits.objects.get(code="gestionnaire")
        self.client.post(f"/administration/profils/{profil.code}/", {
            "nom": "Coordination", "description": "Organise les activités.", **profil.droits_dict(),
            "peut_pointer": "on" if profil.peut_pointer else "", "double_authentification": "on",
        })
        profil.refresh_from_db()
        self.assertEqual((profil.nom, profil.code), ("Coordination", "gestionnaire"))
        evenement = Evenement.objects.get(action="modele_droits_modifie")
        self.assertIn("nom", evenement.details)

    def test_supprimer_un_profil_sans_toucher_aux_comptes(self):
        profil = ModeleDroits.objects.get(code="gestionnaire")
        julie = creer_agent("gestionnaire", nom="Julie Rey")
        julie.profil = profil
        julie.save()
        avant = Agent.objects.get(pk=julie.pk).droits_dict()
        page = self.client.get(f"/administration/profils/{profil.code}/")
        self.assertContains(page, "1 compte a ce profil")
        self.client.post(f"/administration/profils/{profil.code}/supprimer/")
        self.assertFalse(ModeleDroits.objects.filter(code="gestionnaire").exists())
        julie = Agent.objects.get(pk=julie.pk)
        self.assertIsNone(julie.profil)
        self.assertEqual(julie.droits_dict(), avant)
        evenement = Evenement.objects.get(action="modele_droits_supprime")
        self.assertEqual(evenement.details["comptes_concernes"], ["Julie Rey"])
        self.assertContains(self.client.get(f"/administration/collegues/{julie.uuid}/"), "Droits personnalisés")

    def test_administrateur_jamais_supprime(self):
        page = self.client.get("/administration/profils/administrateur/")
        self.assertNotContains(page, "Supprimer le profil")
        self.client.post("/administration/profils/administrateur/supprimer/")
        self.assertTrue(ModeleDroits.objects.filter(code="administrateur").exists())

    def test_reserve_a_qui_gere_les_comptes(self):
        client = Client()
        connecter(client, creer_agent("agent", comptes=False))
        self.assertEqual(client.get("/administration/profils/creer/").status_code, 403)
        self.assertEqual(client.post("/administration/profils/animateur/supprimer/").status_code, 403)
        self.assertTrue(ModeleDroits.objects.filter(code="animateur").exists())
