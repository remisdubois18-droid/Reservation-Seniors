"""Administration des référentiels (activités, formules, sites, lieux, intervenants)."""

from django.test import Client, TestCase

from core.models import Activite, DroitSecteur, Ensemble, Evenement, Formule, Intervenant, Lieu, Niveau
from core.permissions import Droits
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


class ReferentielsParSite(TestCase):
    """Compte qui a des réglages par site ou par activité : il ne règle que ce qu'il peut modifier."""

    def setUp(self):
        self.mda = ensemble("Maison des Aînés")
        self.utv = ensemble("Université du Temps de Vivre")
        self.gym = creer_activite("Gym douce", ens=self.mda)
        self.num = creer_activite("Atelier numérique", ens=self.utv)
        self.salle_mda = Lieu.objects.create(nom="Salle A")
        self.salle_mda.sites.set([self.mda])
        self.partagee = Lieu.objects.create(nom="Gymnase")
        self.partagee.sites.set([self.mda, self.utv])
        self.agent = creer_agent("agent", niveau_general=Niveau.LECTURE)
        DroitSecteur.objects.create(agent=self.agent, ensemble=self.mda, niveau=Niveau.MODIFICATION)
        self.client = Client()
        connecter(self.client, self.agent)

    def _codes(self, *adresses):
        return [self.client.get(adresse).status_code for adresse in adresses]

    def test_son_site_seulement(self):
        self.assertEqual(self._codes(
            f"/administration/listes/sites/{self.mda.uuid}/", f"/administration/listes/lieux/{self.salle_mda.uuid}/",
            f"/administration/activites/{self.gym.uuid}/", "/administration/listes/lieux/nouveau/",
        ), [200] * 4)
        self.assertEqual(self._codes(
            f"/administration/listes/sites/{self.utv.uuid}/", f"/administration/listes/lieux/{self.partagee.uuid}/",
            f"/administration/activites/{self.num.uuid}/", "/administration/listes/sites/nouveau/",
            "/administration/listes/formules/", "/administration/listes/formules/nouveau/",
        ), [403] * 6)

    def test_envois_refuses(self):
        self.client.post(f"/administration/listes/sites/{self.utv.uuid}/", {"nom": "Autre", "ordre": "1"})
        self.client.post(f"/administration/activites/{self.num.uuid}/supprimer/", {"action": "supprimer"})
        self.client.post("/administration/listes/lieux/nouveau/", {"nom": "B", "sites": [self.utv.pk], "actif": "on"})
        self.client.post("/administration/activites/nouvelle/", {
            "nom": "Yoga", "ensemble": self.utv.pk, "capacite_defaut": "12", "pictogramme": "a_gym",
            "couleur": "sarcelle", "formules": [Formule.objects.get(nom="UTV").pk], "actif": "on"})
        self.utv.refresh_from_db()
        self.assertEqual(self.utv.nom, "Université du Temps de Vivre")
        self.assertTrue(Activite.objects.filter(pk=self.num.pk).exists())
        self.assertFalse(Lieu.objects.filter(nom="B").exists() or Activite.objects.filter(nom="Yoga").exists())

    def test_ecrans_sans_ce_qu_il_ne_regle_pas(self):
        page = self.client.get("/administration/sites-et-lieux/")
        self.assertContains(page, "Modifier le site", count=1)
        self.assertNotContains(page, "Ajouter un site")
        self.assertContains(page, "Gymnase")
        self.assertNotContains(page, str(self.partagee.uuid))
        page = self.client.get("/administration/activites/")
        self.assertContains(page, "Gym douce")
        self.assertNotContains(page, "Atelier numérique")
        self.assertNotContains(self.client.get("/administration/"), "Gérer les formules")

    def test_site_retire_d_un_droit_general(self):
        agent = creer_agent("agent")
        DroitSecteur.objects.create(agent=agent, ensemble=self.utv, niveau=Niveau.LECTURE)
        droits = Droits(agent)
        self.assertTrue(droits.peut_regler_site(self.mda) and droits.peut_regler_listes())
        self.assertFalse(droits.peut_regler_site(self.utv) or droits.peut_regler_lieu(self.partagee))

    def test_intervenants_de_ses_activites_seulement(self):
        ici, ailleurs = Intervenant.objects.create(nom="Ici"), Intervenant.objects.create(nom="Ailleurs")
        Activite.objects.filter(pk=self.gym.pk).update(intervenant_defaut=ici)
        ailleurs.activites_pointees.set([self.num])
        self.assertEqual(self._codes(f"/administration/intervenants/{ici.uuid}/",
                                     f"/administration/intervenants/{ailleurs.uuid}/"), [200, 200])
        # Avec les comptes, la page s'ouvre seulement pour rendre un lien inutilisable : nom et statut non modifiables.
        self.assertNotContains(self.client.get(f"/administration/intervenants/{ailleurs.uuid}/"), 'name="nom"')
        self.client.post(f"/administration/intervenants/{ailleurs.uuid}/", {"nom": "Autre"})
        ailleurs.refresh_from_db()
        self.assertEqual((ailleurs.nom, ailleurs.actif), ("Ailleurs", True))
        type(self.agent).objects.filter(pk=self.agent.pk).update(comptes=False)
        self.assertEqual(self._codes(f"/administration/intervenants/{ailleurs.uuid}/"), [403])

    def test_administrateur_regle_tout(self):
        administrateur = creer_agent("administrateur")
        DroitSecteur.objects.create(agent=administrateur, ensemble=self.utv, niveau=Niveau.LECTURE)
        droits = Droits(administrateur)
        self.assertTrue(droits.peut_regler_site(self.utv) and droits.peut_regler_activite(self.num))

    def test_lieu_partage_avec_un_site_desactive(self):
        Ensemble.objects.filter(pk=self.utv.pk).update(actif=False)
        self.assertTrue(Droits(self.agent).peut_regler_lieu(Lieu.objects.get(pk=self.partagee.pk)))

    def test_compte_sans_reglage_par_site_inchange(self):
        droits = Droits(creer_agent("agent", niveau_general=Niveau.LECTURE))
        self.assertTrue(droits.peut_regler_site(self.utv) and droits.peut_regler_activite(self.num)
                        and droits.peut_regler_listes() and droits.peut_regler_lieu(self.partagee))
