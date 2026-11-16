"""Administration des référentiels (activités, formules, sites, lieux, intervenants)."""

from django.test import Client, TestCase

from core.models import Activite, Ensemble, Evenement, Formule
from core.tests.fabriques import connecter, creer_activite, creer_agent, ensemble


class Referentiels(TestCase):
    def setUp(self):
        self.client = Client()
        connecter(self.client, creer_agent())

    def test_creer_une_activite_avec_ses_formules(self):
        reponse = self.client.post("/administration/activites/nouvelle/", {
            "nom": "Yoga", "ensemble": ensemble().pk, "description": "Souplesse", "capacite_defaut": "12",
            "pictogramme": "a_gym", "couleur": "sarcelle", "formules": [Formule.objects.get(nom="UTV").pk],
            "actif": "on", "lieu_defaut": "", "intervenant_defaut": "",
        })
        self.assertRedirects(reponse, "/administration/activites/", fetch_redirect_response=False)
        activite = Activite.objects.get(nom="Yoga")
        self.assertEqual(list(activite.formules.values_list("nom", flat=True)), ["UTV"])
        self.assertTrue(Evenement.objects.filter(action="activite_creee").exists())

    def test_au_moins_une_formule(self):
        reponse = self.client.post("/administration/activites/nouvelle/", {
            "nom": "Yoga", "ensemble": ensemble().pk, "capacite_defaut": "12", "pictogramme": "a_gym",
            "couleur": "vert",
        })
        self.assertContains(reponse, "Cochez au moins une formule")

    def test_modifier_une_activite(self):
        activite = creer_activite("Gym")
        page = self.client.get(f"/administration/activites/{activite.uuid}/")
        self.assertContains(page, "Modifier « Gym »")

    def test_formules_nombre_et_noms_modifiables(self):
        self.client.post("/administration/listes/formules/nouveau/", {"nom": "Formule 3", "ordre": "4", "actif": "on"})
        self.assertTrue(Formule.objects.filter(nom="Formule 3").exists())
        f1 = Formule.objects.get(nom="Formule 1")
        self.client.post(f"/administration/listes/formules/{f1.uuid}/", {"nom": "Formule Découverte", "ordre": "1"})
        f1.refresh_from_db()
        self.assertEqual(f1.nom, "Formule Découverte")
        self.assertFalse(f1.actif)
        self.assertContains(self.client.get("/administration/listes/formules/"), "Formule Découverte")

    def test_sites_lieux_intervenants(self):
        site = Ensemble.objects.first()
        for code, donnees in (
            ("lieux", {"nom": "Salle 4", "sites": [site.pk], "actif": "on"}),
            ("sites", {"nom": "Piscine municipale", "adresse": "1 avenue du Stade", "ordre": "3", "actif": "on"}),
        ):
            reponse = self.client.post(f"/administration/listes/{code}/nouveau/", donnees)
            self.assertEqual(reponse.status_code, 302, code)
        reponse = self.client.post("/administration/intervenants/nouveau/",
                                   {"nom": "Anne Vidal", "exterieur": "on", "actif": "on"})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(self.client.get("/administration/listes/inconnu/").status_code, 404)

    def test_reserve_a_qui_en_a_le_droit(self):
        client = Client()
        connecter(client, creer_agent(referentiels=False))
        self.assertEqual(client.get("/administration/activites/").status_code, 403)
        self.assertEqual(client.get("/administration/listes/formules/").status_code, 403)
